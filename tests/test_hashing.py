"""64-битные перцептивные хэши: хранение в INTEGER и расстояние Хэмминга.

SQLite хранит INTEGER как signed 64-bit, а phash/dhash — беззнаковые 64 бита.
Значение >= 2^63 либо не записывается вовсе (Python-драйвер: OverflowError),
либо молча становится REAL и теряет младшие биты (сырой SQL) — и дубли
перестают находиться. Поэтому хэш проходит через to_db_signed/from_db_signed.
"""

from __future__ import annotations

import pytest

from app.db.connection import init_db
from app.db.hashing import MASK64, from_db_signed, hamming_distance, to_db_signed


@pytest.fixture()
def db(tmp_path):
    conn = init_db(tmp_path / "catalog.db")
    yield conn
    conn.close()


def insert_with_phash(conn, phash_value: int) -> str:
    cur = conn.execute(
        "INSERT INTO content_registry "
        "(volume_id, relative_path, filename, extension, media_type, file_size, phash) "
        "VALUES (1, '/', 'a.jpg', 'jpg', 'PHOTO', 1, ?)",
        (phash_value,),
    )
    return conn.execute(
        "SELECT typeof(phash) AS t, phash AS v FROM content_registry WHERE id=?",
        (cur.lastrowid,),
    ).fetchone()


# ─── Конвертация ────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "unsigned",
    [0, 1, (1 << 63) - 1, 1 << 63, (1 << 64) - 1, 0xDEADBEEFCAFEBABE],
)
def test_roundtrip_preserves_bits(unsigned):
    assert from_db_signed(to_db_signed(unsigned)) == unsigned


def test_roundtrip_random_values():
    import random
    for _ in range(1000):
        value = random.getrandbits(64)
        assert from_db_signed(to_db_signed(value)) == value


def test_signed_mapping():
    assert to_db_signed(0) == 0
    assert to_db_signed((1 << 63) - 1) == (1 << 63) - 1       # максимум signed
    assert to_db_signed(1 << 63) == -(1 << 63)                # первый «перевёрнутый»
    assert to_db_signed((1 << 64) - 1) == -1                  # все биты = -1


# ─── Хранение в колонке INTEGER ─────────────────────────────────────────────
def test_stays_integer_and_survives_roundtrip(db):
    """Хэш со старшим битом: колонка остаётся integer, биты не теряются."""
    big = 0xFFFFFFFFFFFFFFFF
    row = insert_with_phash(db, to_db_signed(big))
    assert row["t"] == "integer", "иначе SQLite хранит REAL и теряет младшие биты"
    assert from_db_signed(row["v"]) == big


def test_naive_big_hash_breaks_in_two_ways(db):
    """Демонстрация проблемы, ради которой существует to_db_signed."""
    big = 0xFFFFFFFFFFFFFFFF

    # 1. Python-драйвер вообще отказывается писать такое значение
    with pytest.raises(OverflowError):
        db.execute("UPDATE content_registry SET phash = ? WHERE id = 1", (big,))

    # 2. Сырой SQL молча сохраняет REAL — точность уже потеряна
    cur = db.execute(
        "INSERT INTO content_registry "
        "(volume_id, relative_path, filename, extension, media_type, file_size) "
        "VALUES (1, '/', 'b.jpg', 'jpg', 'PHOTO', 1)"
    )
    db.execute(f"UPDATE content_registry SET phash = {big} WHERE id = {cur.lastrowid}")
    row = db.execute(
        "SELECT typeof(phash) AS t, phash AS v FROM content_registry WHERE id=?",
        (cur.lastrowid,),
    ).fetchone()
    assert row["t"] == "real"
    assert from_db_signed(int(row["v"])) != big


# ─── Расстояние Хэмминга ────────────────────────────────────────────────────
def test_hamming_basics():
    assert hamming_distance(0, 0) == 0
    assert hamming_distance(to_db_signed(0b1010), to_db_signed(0b1000)) == 1
    assert hamming_distance(to_db_signed(0), to_db_signed(MASK64)) == 64


def test_hamming_is_sign_agnostic():
    """Расстояние одинаково, что сравниваем мы, что сравнивал бы SQL-запрос."""
    a, b = to_db_signed(0xFFFF), to_db_signed(0x0FFF)
    assert hamming_distance(a, b) == hamming_distance(from_db_signed(a), from_db_signed(b))
