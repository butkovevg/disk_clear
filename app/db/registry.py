"""Реестр контента: вставка одной записи и добавление файла по пути.

Уровни логирования (см. add_file_by_path):
    DEBUG   — детали разбора пути и того, что осталось None и почему
    INFO    — строка успешно добавлена в БД
    WARNING — файл не найден / не читается: file_size и sha256 остаются None
    ERROR   — БД отклонила запись (нарушение ограничений)
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

from app.core.categories import extension_to_category
from app.core.log_config import get_logger
from app.db.connection import CONTENT_STATUSES, MEDIA_TYPES, normalize_enum, normalize_extension
from app.db.hashing import to_db_signed

logger = get_logger(__name__)

# Форматы фотоаппаратов -> media_type = RAW. Проверяются ДО справочника категорий:
# cr2/nef/dng/dng там лежат в images, но для нас это RAW-снимок, а «фото».
RAW_EXTENSIONS = frozenset({
    "3fr", "arw", "cr2", "cr3", "dcr", "dng", "erf", "iiq", "kdc", "mos",
    "mrw", "nef", "orf", "pef", "raf", "raw", "rw2", "sr2", "srw", "x3f",
})

_CHUNK_SIZE = 1024 * 1024


def insert_record(
    conn: sqlite3.Connection,
    *,
    volume_id: int,
    relative_path: str,
    filename: str,
    extension: str,
    media_type: str | None,
    file_size: int | None,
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
      None разрешён (миграция 002) — «параметр не удалось получить».
    * extension — нижний регистр без точки ('.JPG' -> 'jpg');
    * phash, dhash — 64-битный беззнаковый хэш -> signed INTEGER (см. hashing.py).
    * file_size — None разрешён (миграция 002): файл не найден / не читается.
    """
    media_type = normalize_enum(media_type, MEDIA_TYPES, "media_type")  # type: ignore[assignment]
    status = normalize_enum(status, CONTENT_STATUSES, "status")         # type: ignore[assignment]

    if volume_id is None or relative_path is None or filename is None:
        raise ValueError("volume_id, relative_path и filename обязательны")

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


# ─── Добавление файла по полному пути ───────────────────────────────────────

def _classify_media_type(extension: str) -> str | None:
    """Расширение -> 'PHOTO' | 'VIDEO' | 'RAW'; нет уверенности -> None."""
    if not extension:
        return None
    if extension in RAW_EXTENSIONS:
        return "RAW"
    category = extension_to_category().get(extension)
    if category == "images":
        return "PHOTO"
    if category == "video":
        return "VIDEO"
    return None


def _sha256_of(path: Path) -> str:
    """SHA-256 файла кусками по 1 МиБ (файлы-видео целиком в память не грузим)."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def add_file_by_path(
    conn: sqlite3.Connection,
    file_path: str | Path,
    *,
    volume_id: int = 1,
    status: str = "UNPROCESSED",
    notes: str | None = None,
    comment: str | None = None,
    with_sha256: bool = True,
) -> dict[str, Any]:
    """Заполняет строку content_registry по полному пути к файлу.

    Что берётся из файла/пути:
        filename, relative_path (родительский каталог), extension,
        media_type (по расширению: RAW/PHOTO/VIDEO), file_size (stat), sha256 (чтение).
    Что не удалось получить — остаётся None:
        файл не найден/не читается -> file_size, sha256;
        расширение неизвестно      -> media_type;
        pixel_sha256/phash/dhash   -> требуют декодирования изображения (не подключено);
        mt                         -> семантика поля в ТЗ не раскрыта.

    volume_id: справочника дисков пока нет, поэтому диск задаётся параметром
    (по умолчанию 1). notes/comment/status — тоже параметры, значения по ТЗ.

    Возвращает строку КАК ОНА ЛЕГЛА В БД (полный SELECT по id, включая
    first_seen_at и id). При нарушении ограничений — лог ERROR и исключение.
    """
    path = Path(file_path)
    logger.debug("add_file_by_path: разбор пути %s", path)

    filename = path.name
    if not filename:
        logger.error("add_file_by_path: путь не указывает на файл: %r", str(path))
        raise ValueError(f"путь должен указывать на файл, получено: {path!s}")

    relative_path = str(path.parent)
    extension = normalize_extension(path.suffix)
    media_type = _classify_media_type(extension)
    if media_type is None:
        logger.debug(
            "add_file_by_path: медиатип определить не удалось (extension=%r) -> media_type=None",
            extension or "<нет расширения>",
        )
    else:
        logger.debug(
            "add_file_by_path: extension=%r -> media_type=%s", extension, media_type
        )

    file_size: int | None = None
    sha256: str | None = None

    if path.is_file():
        try:
            file_size = path.stat().st_size
            logger.debug("add_file_by_path: размер %d байт", file_size)
        except OSError as exc:
            logger.warning(
                "add_file_by_path: stat не удался для %s (%s) -> file_size=None", path, exc
            )
        if with_sha256:
            try:
                sha256 = _sha256_of(path)
                logger.debug("add_file_by_path: sha256 посчитан (%s...)", sha256[:12])
            except OSError as exc:
                logger.warning(
                    "add_file_by_path: не удалось прочитать %s (%s) -> sha256=None", path, exc
                )
        else:
            logger.debug("add_file_by_path: вычисление sha256 отключено -> sha256=None")
    else:
        logger.warning(
            "add_file_by_path: файл не найден или это не файл: %s "
            "-> file_size=None, sha256=None (остальные поля заполняются)",
            path,
        )

    logger.debug(
        "add_file_by_path: pixel_sha256/phash/dhash требуют декодирования изображения -> None; "
        "mt: семантика неизвестна -> None; volume_id=%s%s",
        volume_id,
        " (по умолчанию: справочника дисков пока нет)" if volume_id == 1 else "",
    )

    try:
        id_ = insert_record(
            conn,
            volume_id=volume_id,
            relative_path=relative_path,
            filename=filename,
            extension=extension,
            media_type=media_type,
            file_size=file_size,
            sha256=sha256,
            status=status,
            notes=notes,
            comment=comment,
        )
    except (sqlite3.IntegrityError, ValueError):
        logger.error(
            "add_file_by_path: не удалось сохранить запись: path=%s volume_id=%s",
            path,
            volume_id,
            exc_info=True,
        )
        raise

    row = conn.execute(
        "SELECT * FROM content_registry WHERE id = ?", (id_,)
    ).fetchone()
    result = dict(row)
    logger.info(
        "add_file_by_path: добавлена запись id=%s path=%s size=%s media_type=%s status=%s",
        result["id"],
        path,
        result["file_size"],
        result["media_type"],
        result["status"],
    )
    return result
