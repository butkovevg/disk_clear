"""Работа с SQLite: подключение, применение миграций, нормализация значений.

SQLite в Python — «голый» модуль sqlite3: нет пула соединений, нет автоматического
создания папки, нет включённых внешних ключей. Здесь всё это собрано в одном месте.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Iterator

from app.core.config import get_settings

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
SCHEMA_VERSION = 1


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Открывает БД с настройками, которые нужны этой схеме.

    * foreign_keys=ON — соединение-локальная настройка, по умолчанию ВЫКЛЮЧЕНА.
    * WAL — параллельное чтение во время записи (сканер пишет, UI читает).
    * busy_timeout — вместо мгновенного 'database is locked'.
    * row_factory — строки как объекты с доступом по имени колонки.
    * check_same_thread=False — эндпоинты FastAPI выполняются в threadpool,
      поэтому соединение, созданное в одном потоке, используется в другом.
      Это безопасно: на каждый запрос создаётся свежее соединение (get_db),
      а тесты используют соединение последовательно, без параллельного доступа.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path, timeout=30.0, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def apply_migrations(conn: sqlite3.Connection, migrations_dir: Path | None = None) -> int:
    """Применяет недостающие .sql-файлы пачками и возвращает новую user_version.

    Идемпотентно: повторный вызов ничего не делает. Версия схемы хранится в
    PRAGMA user_version — отдельная таблица migrations не нужна.
    """
    directory = migrations_dir or MIGRATIONS_DIR
    current = conn.execute("PRAGMA user_version").fetchone()[0]

    files = sorted(directory.glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"no migrations found in {directory}")

    for sql_file in files:
        version = int(sql_file.stem.split("_", 1)[0])   # 001_init.sql -> 1
        if version <= current:
            continue
        logger.info("applying migration", extra={"file": sql_file.name, "version": version})
        conn.executescript(sql_file.read_text(encoding="utf-8"))
        current = version

    return conn.execute("PRAGMA user_version").fetchone()[0]


def init_db(db_path: str | Path) -> sqlite3.Connection:
    """Открывает (или создаёт) БД и доводит схему до актуальной версии."""
    conn = connect(db_path)
    version = apply_migrations(conn)
    logger.info("database ready", extra={"db": str(db_path), "schema_version": version})
    return conn


def get_db() -> Iterator[sqlite3.Connection]:
    """FastAPI-зависимость: соединение на один запрос.

    Схема доводится до актуальной версии (идемпотентно и дёшево — проверка
    user_version), после ответа соединение закрывается.
    """
    conn = connect(get_settings().db_path)
    try:
        apply_migrations(conn)
        yield conn
    finally:
        conn.close()


# ─── Нормализация значений ───────────────────────────────────────────────────
# Схема — единственный источник правды: CHECK-ограничения в 001_init.sql.
# Здесь те же наборы, чтобы падать раньше с понятным сообщением,
# а не ловить IntegrityError из недр sqlite3.
MEDIA_TYPES = ("PHOTO", "VIDEO", "RAW")
CONTENT_STATUSES = (
    "UNPROCESSED", "ARCHIVED", "BLACKLISTED", "QUARANTINE", "DUPLICATE_SIMILAR", "DOCUMENTS",
)


def normalize_enum(value: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    """Приводит значение к верхнему регистру и проверяет по списку.

    Ровно та проблема, от которой защищают CHECK: 'Archived' != 'ARCHIVED'.
    """
    if value is None:
        return None
    normalized = value.strip().upper()
    if normalized not in allowed:
        raise ValueError(f"{field}={value!r} is not one of {allowed}")
    return normalized


def normalize_extension(ext: str) -> str:
    """'.JPG' / 'JPG' / 'jpg' -> 'jpg': в колонке extension — нижний регистр без точки."""
    return ext.strip().lower().lstrip(".")
