"""Реестр контента: вставка одной записи.

Функция вставляет РОВНО ОДНУ строку (по ТЗ: «добавляй при помощи функции
1 запись в таблицу») и возвращает её id. Пакетная загрузка — цикл вызовов
или отдельная функция, когда понадобится.
"""

from __future__ import annotations

import sqlite3

from app.db.connection import CONTENT_STATUSES, MEDIA_TYPES, normalize_enum, normalize_extension
from app.db.hashing import to_db_signed


def insert_record(
    conn: sqlite3.Connection,
    *,
    volume_id: int,
    relative_path: str,
    filename: str,
    extension: str,
    media_type: str,
    file_size: int,
    sha256: str | None = None,
    pixel_sha256: str | None = None,
    phash: int | None = None,
    dhash: int | None = None,
    status: str = "UNPROCESSED",
    notes: str | None = None,
    comment: str | None = None,
    mt: str | None = None,
) -> int:
    """Вставляет одну запись в content_registry и возвращает её id.

    Что нормализуется до записи (чтобы в базу не попали сюрпризы):
    * media_type, status — к верхнему регистру и по списку из схемы
      ('photo' -> 'PHOTO'; неизвестное значение -> ValueError, а не IntegrityError);
    * extension — нижний регистр без точки ('.JPG' -> 'jpg');
    * phash, dhash — 64-битный беззнаковый хэш -> signed INTEGER (см. hashing.py).
    """
    media_type = normalize_enum(media_type, MEDIA_TYPES, "media_type")  # type: ignore[assignment]
    status = normalize_enum(status, CONTENT_STATUSES, "status")         # type: ignore[assignment]

    if volume_id is None or relative_path is None or filename is None:
        raise ValueError("volume_id, relative_path и filename обязательны")
    if file_size is None:
        raise ValueError("file_size обязателен")

    cur = conn.execute(
        """
        INSERT INTO content_registry (
            volume_id, relative_path, filename, extension,
            media_type, file_size,
            sha256, pixel_sha256, phash, dhash,
            status, notes, comment, mt
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            volume_id,
            relative_path,
            filename,
            normalize_extension(extension),
            media_type,
            file_size,
            sha256,
            pixel_sha256,
            to_db_signed(phash) if phash is not None else None,
            to_db_signed(dhash) if dhash is not None else None,
            status,
            notes,
            comment,
            mt,
        ),
    )
    return cur.lastrowid
