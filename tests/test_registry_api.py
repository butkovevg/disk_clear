"""Тесты эндпоинта GET /api/v1/registry/ids (реестр контента в SQLite)."""

from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from app.api.routes import REGISTRY_IDS_SQL
from app.db.connection import get_db, init_db
from app.db.registry import insert_record
from app.main import app

client = TestClient(app)


@pytest.fixture()
def db(tmp_path):
    """Отдельная БД на тест + подмена зависимости get_db."""
    conn = init_db(tmp_path / "registry_test.db")

    def override_get_db():
        yield conn

    app.dependency_overrides[get_db] = override_get_db
    yield conn
    app.dependency_overrides.pop(get_db, None)
    conn.close()


def seed(conn, n: int) -> None:
    """Вставляет n записей через insert_record — id получатся ровно 1..n."""
    for i in range(1, n + 1):
        insert_record(
            conn,
            volume_id=1,
            relative_path="DCIM/100PHOTO",
            filename=f"IMG_{i:04d}.jpg",
            extension="jpg",
            media_type="PHOTO",
            file_size=1000 + i,
        )


def test_sql_matches_spec():
    """Запрос к таблице выбирает id с 1 по 11 — как в ТЗ."""
    normalized = " ".join(REGISTRY_IDS_SQL.split())
    assert "content_registry" in normalized
    assert "id BETWEEN 1 AND 11" in normalized
    assert "ORDER BY id" in normalized


def test_empty_registry_returns_empty_list(db):
    r = client.get("/api/v1/registry/ids")
    assert r.status_code == 200, r.text
    assert r.json() == {"ids": [], "count": 0}


def test_eleven_records_return_ids_1_to_11(db):
    seed(db, 11)
    r = client.get("/api/v1/registry/ids")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ids"] == list(range(1, 12))
    assert body["count"] == 11
    assert r.headers["X-Request-ID"]


def test_more_than_eleven_records_are_clipped(db):
    """Запрос ограничен BETWEEN 1 AND 11: 15 записей -> по-прежнему 1..11."""
    seed(db, 15)
    r = client.get("/api/v1/registry/ids")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ids"] == list(range(1, 12))
    assert body["count"] == 11


def test_partial_registry(db):
    """Меньше 11 записей — возвращаются те, что есть, по возрастанию."""
    seed(db, 4)
    r = client.get("/api/v1/registry/ids")
    assert r.status_code == 200, r.text
    assert r.json() == {"ids": [1, 2, 3, 4], "count": 4}


def test_response_shape(db):
    seed(db, 11)
    body = client.get("/api/v1/registry/ids").json()
    assert set(body) == {"ids", "count"}
    assert all(isinstance(i, int) for i in body["ids"])
    assert body["ids"] == sorted(body["ids"])


# ─── POST /api/v1/registry/files: заполнение атрибутов ──────────────────────
def test_post_add_file_fills_attributes(db, tmp_path):
    f = tmp_path / "IMG_0001.JPG"
    f.write_bytes(b"picture")
    r = client.post("/api/v1/registry/files", json={"path": str(f)})
    assert r.status_code == 200, r.text
    body = r.json()

    # атрибуты из файла
    assert body["filename"] == "IMG_0001.JPG"
    assert body["extension"] == "jpg"
    assert body["media_type"] == "PHOTO"
    assert body["file_size"] == 7
    assert body["sha256"] == hashlib.sha256(b"picture").hexdigest()
    assert body["relative_path"] == str(tmp_path)
    # атрибуты по умолчанию / из запроса
    assert body["id"] == 1
    assert body["volume_id"] == 1
    assert body["status"] == "UNPROCESSED"
    assert body["notes"] is None and body["comment"] is None
    assert body["phash"] is None and body["mt"] is None

    # ответ == строка в БД
    stored = dict(db.execute("SELECT * FROM content_registry WHERE id = 1").fetchone())
    assert body == stored


def test_post_add_file_missing_file_returns_nulls(db, tmp_path):
    """Файл не найден -> 200 (не 404): строка создаётся, недоступное = null."""
    r = client.post("/api/v1/registry/files", json={"path": str(tmp_path / "NOPE.jpg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["file_size"] is None
    assert body["sha256"] is None
    assert body["media_type"] == "PHOTO"      # по расширению определяется и так
    assert body["filename"] == "NOPE.jpg"


def test_post_add_file_attributes_from_request(db, tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    r = client.post(
        "/api/v1/registry/files",
        json={
            "path": str(f),
            "volume_id": 3,
            "status": "archived",             # регистр нормализуется
            "notes": "со старого диска",
            "comment": "сверено вручную",
            "with_sha256": False,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["volume_id"] == 3
    assert body["status"] == "ARCHIVED"
    assert body["notes"] == "со старого диска"
    assert body["comment"] == "сверено вручную"
    assert body["sha256"] is None              # отключено параметром
    assert body["file_size"] == 1              # размер известен всё равно


def test_post_add_file_unknown_extension_null_media(db, tmp_path):
    f = tmp_path / "data.xyz"
    f.write_bytes(b"123")
    r = client.post("/api/v1/registry/files", json={"path": str(f)})
    assert r.status_code == 200, r.text
    assert r.json()["media_type"] is None


def test_post_add_file_bad_status_400(db, tmp_path):
    f = tmp_path / "a.jpg"
    f.write_bytes(b"x")
    r = client.post("/api/v1/registry/files", json={"path": str(f), "status": "DELETED"})
    assert r.status_code == 400
    assert "status" in r.json()["detail"]


def test_post_add_file_empty_path_400(db):
    r = client.post("/api/v1/registry/files", json={"path": ""})
    assert r.status_code == 400
    assert "на файл" in r.json()["detail"]


def test_post_add_file_requires_path_422(db):
    r = client.post("/api/v1/registry/files", json={})
    assert r.status_code == 422


def test_get_ids_still_works_after_post(db, tmp_path):
    f = tmp_path / "b.jpg"
    f.write_bytes(b"x")
    client.post("/api/v1/registry/files", json={"path": str(f)})
    body = client.get("/api/v1/registry/ids").json()
    assert body == {"ids": [1], "count": 1}
