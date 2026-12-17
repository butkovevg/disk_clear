"""Тесты схемы реестра контента: колонки, CHECK, автоинкремент, нормализация."""

from __future__ import annotations

import sqlite3

import pytest

from app.db.connection import (
    CONTENT_STATUSES,
    MEDIA_TYPES,
    apply_migrations,
    connect,
    init_db,
    normalize_enum,
    normalize_extension,
)
from app.db.hashing import from_db_signed, to_db_signed
from app.db.registry import insert_record

EXPECTED_COLUMNS = [
    "id", "volume_id", "relative_path", "filename", "extension",
    "media_type", "file_size",
    "sha256", "pixel_sha256", "phash", "dhash",
    "status", "notes", "comment", "mt",
]


@pytest.fixture()
def db(tmp_path):
    conn = init_db(tmp_path / "catalog.db")
    yield conn
    conn.close()


def insert_row(conn, **kw):
    """Вставляет строку с обязательными полями; остальное — из kw."""
    row = {
        "volume_id": 1,
        "relative_path": "DCIM/100PHOTO",
        "filename": "IMG_0001.jpg",
        "extension": "jpg",
        "media_type": "PHOTO",
        "file_size": 1024,
        **kw,
    }
    names = ", ".join(row)
    marks = ", ".join("?" * len(row))
    cur = conn.execute(
        f"INSERT INTO content_registry ({names}) VALUES ({marks})", tuple(row.values())
    )
    return cur.lastrowid


# ─── Миграции и подключение ─────────────────────────────────────────────────
def test_init_is_idempotent(tmp_path):
    path = tmp_path / "catalog.db"
    conn = init_db(path)
    conn.close()
    conn = init_db(path)                      # второй раз — без ошибок
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    conn.close()


def test_foreign_keys_and_wal_enabled(db):
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_connect_creates_parent_directory(tmp_path):
    nested = tmp_path / "a" / "b" / "catalog.db"
    conn = init_db(nested)
    assert nested.exists()
    conn.close()


def test_apply_migrations_returns_current_version(db):
    assert apply_migrations(db) == 2


# ─── Колонки — ровно как в ТЗ ───────────────────────────────────────────────
def test_table_has_exact_columns_from_spec(db):
    columns = [row["name"] for row in db.execute("PRAGMA table_info(content_registry)")]
    assert columns == EXPECTED_COLUMNS


def test_id_is_autoincrement_primary_key(db):
    id1 = insert_row(db)
    id2 = insert_row(db)
    assert (id1, id2) == (1, 2)
    rows = db.execute("PRAGMA table_info(content_registry)").fetchall()
    row = next(r for r in rows if r["name"] == "id")
    assert row["pk"] == 1 and row["notnull"] == 0


# ─── CHECK: ровно те enum, что указаны в комментариях ТЗ ────────────────────
def test_media_type_rejects_unknown_value(db):
    with pytest.raises(sqlite3.IntegrityError):
        insert_row(db, media_type="AUDIO")


def test_all_media_types_accepted(db):
    for mt in MEDIA_TYPES:
        insert_row(db, filename=f"a.{mt.lower()}.jpg", media_type=mt)
    assert db.execute("SELECT count(*) FROM content_registry").fetchone()[0] == len(MEDIA_TYPES)


def test_status_rejects_lowercase(db):
    """Главная причина для CHECK: 'archived' != 'ARCHIVED'."""
    with pytest.raises(sqlite3.IntegrityError):
        insert_row(db, status="archived")


def test_all_statuses_accepted_and_default(db):
    for i, status in enumerate(CONTENT_STATUSES):
        insert_row(db, filename=f"{i}.jpg", status=status)
    assert db.execute(
        "SELECT count(*) FROM content_registry WHERE status = 'UNPROCESSED'"
    ).fetchone()[0] == 1                      # одна строка вставлена без status


def test_status_defaults_to_unprocessed(db):
    row = db.execute(
        "SELECT status FROM content_registry WHERE id = ?", (insert_row(db),)
    ).fetchone()
    assert row["status"] == "UNPROCESSED"


# ─── NOT NULL / NULLABLE ────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "column,value",
    [
        ("volume_id", None), ("relative_path", None),
        ("filename", None), ("extension", None),
    ],
)
def test_required_columns_cannot_be_null(db, column, value):
    """Оставшиеся NOT NULL после миграции 002."""
    with pytest.raises(sqlite3.IntegrityError):
        insert_row(db, **{column: value})


def test_migration_002_makes_media_type_and_file_size_nullable(db):
    """002: media_type и file_size допускают None (недоступные параметры)."""
    info = {r["name"]: r for r in db.execute("PRAGMA table_info(content_registry)")}
    assert info["media_type"]["notnull"] == 0
    assert info["file_size"]["notnull"] == 0
    # остальные NOT NULL не тронуты
    assert info["volume_id"]["notnull"] == 1
    assert info["relative_path"]["notnull"] == 1
    assert info["filename"]["notnull"] == 1
    assert info["extension"]["notnull"] == 1
    assert info["status"]["notnull"] == 1


def test_row_with_none_parameters_is_stored(db):
    """Строка с None в media_type/file_size сохраняется (после 002)."""
    id_ = insert_row(db, media_type=None, file_size=None, sha256=None)
    row = db.execute(
        "SELECT media_type, file_size, sha256 FROM content_registry WHERE id=?", (id_,)
    ).fetchone()
    assert row["media_type"] is None
    assert row["file_size"] is None
    assert row["sha256"] is None


def test_hashes_are_nullable(db):
    """Хэши могут отсутствовать: файл ещё не посчитан."""
    id_ = insert_row(db, sha256=None, pixel_sha256=None, phash=None, dhash=None)
    row = db.execute("SELECT sha256, phash FROM content_registry WHERE id=?", (id_,)).fetchone()
    assert row["sha256"] is None and row["phash"] is None


# ─── Нормализация значений ──────────────────────────────────────────────────
def test_normalize_enum():
    assert normalize_enum("archived", CONTENT_STATUSES, "status") == "ARCHIVED"
    assert normalize_enum(" ArchiveD ", CONTENT_STATUSES, "status") == "ARCHIVED"
    assert normalize_enum(None, CONTENT_STATUSES, "status") is None
    with pytest.raises(ValueError, match="is not one of"):
        normalize_enum("DELETED", CONTENT_STATUSES, "status")


def test_normalize_extension():
    assert normalize_extension(".JPG") == "jpg"
    assert normalize_extension("JPG") == "jpg"
    assert normalize_extension(" jpg ") == "jpg"


def test_connect_vs_init_db(tmp_path):
    """connect() не навязывает схему, init_db() — применяет миграции."""
    path = tmp_path / "raw.db"
    conn = connect(path)
    tables = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='content_registry'"
    ).fetchone()[0]
    assert tables == 0
    conn.close()

    conn = init_db(path)
    assert conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='content_registry'"
    ).fetchone()[0] == 1
    conn.close()


# ─── insert_record: одна запись в таблицу ───────────────────────────────────
def insert_via_function(conn, **kw):
    from app.db.registry import insert_record
    defaults = dict(
        volume_id=1,
        relative_path="DCIM/100PHOTO",
        filename="IMG_0001.jpg",
        extension="jpg",
        media_type="PHOTO",
        file_size=2048,
    )
    defaults.update(kw)
    return insert_record(conn, **defaults)


def test_insert_returns_id_and_stores_all_columns(db):
    id_ = insert_via_function(
        db,
        sha256="a" * 64,
        pixel_sha256="b" * 64,
        phash=0xDEADBEEFCAFEBABE,
        dhash=0x0123456789ABCDEF,
        status="ARCHIVED",
        notes="из отчёта",
        comment="проверено вручную",
        mt="2020-07-15 14:30:22",
    )
    row = db.execute("SELECT * FROM content_registry WHERE id=?", (id_,)).fetchone()
    assert id_ == 1
    assert row["volume_id"] == 1
    assert row["relative_path"] == "DCIM/100PHOTO"
    assert row["filename"] == "IMG_0001.jpg"
    assert row["extension"] == "jpg"
    assert row["media_type"] == "PHOTO"
    assert row["file_size"] == 2048
    assert row["sha256"] == "a" * 64
    assert row["pixel_sha256"] == "b" * 64
    assert from_db_signed(row["phash"]) == 0xDEADBEEFCAFEBABE
    assert from_db_signed(row["dhash"]) == 0x0123456789ABCDEF
    assert row["status"] == "ARCHIVED"
    assert row["notes"] == "из отчёта"
    assert row["comment"] == "проверено вручную"
    assert row["mt"] == "2020-07-15 14:30:22"


def test_insert_normalizes_values(db):
    id_ = insert_via_function(db, media_type="photo", status="archived", extension=".JPG")
    row = db.execute("SELECT * FROM content_registry WHERE id=?", (id_,)).fetchone()
    assert row["media_type"] == "PHOTO"
    assert row["status"] == "ARCHIVED"
    assert row["extension"] == "jpg"


def test_insert_rejects_unknown_enum_before_reaching_db(db):
    with pytest.raises(ValueError, match="media_type"):
        insert_via_function(db, media_type="AUDIO")
    with pytest.raises(ValueError, match="status"):
        insert_via_function(db, status="DELETED")
    assert db.execute("SELECT count(*) FROM content_registry").fetchone()[0] == 0


def test_insert_11_rows_gives_ids_1_to_11(db):
    """Ровно тот сценарий, который нужен эндпоинту /api/v1/registry/ids."""
    ids = [insert_via_function(db, filename=f"IMG_{i:04d}.jpg") for i in range(11)]
    assert ids == list(range(1, 12))
    found = [r["id"] for r in db.execute(
        "SELECT id FROM content_registry WHERE id BETWEEN 1 AND 11 ORDER BY id"
    )]
    assert found == list(range(1, 12))
