"""Тесты эндпоинта GET /api/v1/registry/ids (реестр контента в SQLite)."""

from __future__ import annotations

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
