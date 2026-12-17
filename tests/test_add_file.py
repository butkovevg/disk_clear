"""Тесты add_file_by_path: строка реестра по пути к файлу + уровни логирования."""

from __future__ import annotations

import hashlib
import logging
import sqlite3

import pytest

from app.db.connection import init_db
from app.db.registry import add_file_by_path, insert_record

LOGGER = "app.db.registry"


@pytest.fixture()
def db(tmp_path):
    conn = init_db(tmp_path / "catalog.db")
    yield conn
    conn.close()


def make_file(tmp_path, name="IMG_0001.JPG", content=b"photo-bytes"):
    path = tmp_path / name
    path.write_bytes(content)
    return path


# ─── Успешный путь: файл существует ─────────────────────────────────────────
def test_existing_file_fills_row(db, tmp_path, caplog):
    path = make_file(tmp_path, content=b"hello world")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        row = add_file_by_path(db, path)

    assert row["id"] == 1
    assert row["filename"] == "IMG_0001.JPG"       # имя сохраняется как есть
    assert row["extension"] == "jpg"               # расширение нормализовано
    assert row["media_type"] == "PHOTO"
    assert row["file_size"] == len(b"hello world")
    assert row["sha256"] == hashlib.sha256(b"hello world").hexdigest()
    assert row["volume_id"] == 1
    assert row["status"] == "UNPROCESSED"
    assert row["relative_path"] == str(path.parent)

    # возвращённая строка == строка в БД (полный SELECT, включая first_seen_at)
    stored = dict(
        db.execute("SELECT * FROM content_registry WHERE id = ?", (row["id"],)).fetchone()
    )
    assert row == stored

    # уровень INFO: успех отмечен в логе
    assert any(r.levelno == logging.INFO and r.name == LOGGER for r in caplog.records)


def test_missing_file_keeps_nones_and_warns(db, tmp_path, caplog):
    missing = tmp_path / "GONE.jpg"
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        row = add_file_by_path(db, missing)

    assert row["file_size"] is None                # не удалось получить -> None
    assert row["sha256"] is None
    assert row["media_type"] == "PHOTO"            # по расширению определяется и так
    assert row["filename"] == "GONE.jpg"
    assert row["id"] == 1                          # строка всё равно сохранена

    warnings = [r for r in caplog.records
                if r.levelno == logging.WARNING and r.name == LOGGER]
    assert warnings, "файл не найден должен логироваться как WARNING"


def test_directory_logs_warning_and_inserts(db, tmp_path, caplog):
    directory = tmp_path / "bundle.dir"
    directory.mkdir()
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        row = add_file_by_path(db, directory)
    assert row["file_size"] is None and row["sha256"] is None
    assert any(r.levelno == logging.WARNING and r.name == LOGGER for r in caplog.records)


# ─── Классификация media_type ───────────────────────────────────────────────
def test_unknown_extension_gives_media_type_none(db, tmp_path):
    path = make_file(tmp_path, name="data.xyz", content=b"123")
    row = add_file_by_path(db, path)
    assert row["extension"] == "xyz"
    assert row["media_type"] is None
    assert row["file_size"] == 3


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("shot.NEF", "RAW"),        # RAW-набор проверяется до справочника
        ("shot.cr2", "RAW"),
        ("clip.mp4", "VIDEO"),
        ("clip.MOV", "VIDEO"),
        ("pic.png", "PHOTO"),
    ],
)
def test_media_type_classification(db, tmp_path, name, expected):
    path = make_file(tmp_path, name=name, content=b"x")
    assert add_file_by_path(db, path)["media_type"] == expected


def test_no_extension(db, tmp_path):
    path = make_file(tmp_path, name="README", content=b"x")
    row = add_file_by_path(db, path)
    assert row["extension"] == ""
    assert row["media_type"] is None


# ─── Параметры вызова ───────────────────────────────────────────────────────
def test_kwargs_are_passed_through(db, tmp_path):
    path = make_file(tmp_path)
    row = add_file_by_path(
        db, path, volume_id=7, status="archived", notes="с диска 7", comment="сверено"
    )
    assert row["volume_id"] == 7
    assert row["status"] == "ARCHIVED"
    assert row["notes"] == "с диска 7"
    assert row["comment"] == "сверено"


def test_with_sha256_false_keeps_none(db, tmp_path):
    path = make_file(tmp_path)
    row = add_file_by_path(db, path, with_sha256=False)
    assert row["sha256"] is None
    assert row["file_size"] is not None             # размер всё равно известен


def test_empty_path_raises_value_error(db, caplog):
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        with pytest.raises(ValueError, match="на файл"):
            add_file_by_path(db, "")
    assert any(r.levelno == logging.ERROR and r.name == LOGGER for r in caplog.records)


def test_invalid_params_log_error(db, tmp_path, caplog):
    """volume_id=None отклоняется ДО запроса к БД -> ValueError + лог ERROR."""
    path = make_file(tmp_path)
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        with pytest.raises(ValueError, match="обязательны"):
            add_file_by_path(db, path, volume_id=None)  # type: ignore[arg-type]
    assert any(r.levelno == logging.ERROR and r.name == LOGGER for r in caplog.records)
    assert db.execute("SELECT count(*) FROM content_registry").fetchone()[0] == 0


# ─── Взаимодействие с insert_record после 002 ───────────────────────────────
def test_insert_record_accepts_none_file_size(db):
    """Контракт 002: insert_record больше не требует file_size."""
    id_ = insert_record(
        db,
        volume_id=1,
        relative_path="/x",
        filename="a.jpg",
        extension="jpg",
        media_type=None,
        file_size=None,
    )
    row = db.execute(
        "SELECT media_type, file_size FROM content_registry WHERE id = ?", (id_,)
    ).fetchone()
    assert row["media_type"] is None and row["file_size"] is None


def test_debug_level_details(db, tmp_path, caplog):
    """DEBUG-логи: разбор пути, классификация, причины None."""
    path = make_file(tmp_path, name="pic.png", content=b"x")
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        add_file_by_path(db, path)
    debug_text = " | ".join(
        r.getMessage() for r in caplog.records
        if r.levelno == logging.DEBUG and r.name == LOGGER
    )
    assert "разбор пути" in debug_text
    assert "media_type=PHOTO" in debug_text
