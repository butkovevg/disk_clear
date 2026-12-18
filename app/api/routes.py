"""Эндпоинты."""

from __future__ import annotations

import sqlite3
import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.log_config import get_logger
from app.db.connection import get_db
from app.db.registry import add_file_by_path
from app.schemas import (
    AddFileRequest,
    DirectoryCategoriesResponse,
    DirectoryFormatsResponse,
    FindByFormatResponse,
    FormatCategory,
    FormatStat,
    RegistryFileResponse,
    RegistryIdsResponse,
)
from app.services.paths import PathNotAllowedError, resolve_directory
from app.services.scanner import (
    find_files_by_format,
    group_by_category,
    format_variants,
    normalize_format,
    scan_directory,
)

router = APIRouter(tags=["files"])
logger = get_logger(__name__)


@router.get(
    "/api/v1/directory/formats",
    response_model=DirectoryFormatsResponse,
    summary="Форматы файлов в директории",
    responses={
        404: {"description": "Директория не найдена"},
        400: {"description": "Путь не является директорией или запрещён"},
    },
)
async def get_directory_formats(
    path: str = Query(
        ...,
        description="Путь к директории (абсолютный или относительный)",
        examples=["/var/log"],
    ),
    recursive: bool = Query(True, description="Обходить вложенные директории"),
) -> DirectoryFormatsResponse:
    started = time.perf_counter()
    settings = get_settings()

    logger.info(
        "scan requested",
        extra={"requested_path": path, "recursive": recursive},
    )

    # 1. Валидация пути
    try:
        directory = resolve_directory(path)
    except FileNotFoundError:
        logger.warning("directory not found", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Directory not found: {path}",
        ) from None
    except NotADirectoryError:
        logger.warning("path is not a directory", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Path is not a directory: {path}",
        ) from None
    except PathNotAllowedError:
        logger.warning("path not allowed", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path is outside the allowed roots",
        ) from None

    # 2. Сканирование в threadpool: не блокируем event loop
    try:
        result = await run_in_threadpool(
            scan_directory,
            directory,
            recursive=recursive,
            max_depth=settings.max_depth,
        )
    except Exception:
        logger.exception("scan failed", extra={"directory": str(directory)})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to scan directory",
        ) from None

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

    if result.total_files > settings.max_files:
        logger.warning(
            "too many files",
            extra={"directory": str(directory), "total_files": result.total_files},
        )
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Directory contains too many files (>{settings.max_files})",
        )

    stats = [
        FormatStat(format=fmt, count=result.counts[fmt], size_bytes=result.sizes[fmt])
        for fmt in sorted(result.counts)
    ]

    logger.info(
        "scan completed",
        extra={
            "directory": str(directory),
            "recursive": recursive,
            "total_files": result.total_files,
            "formats_count": len(stats),
            "dirs_scanned": result.dirs_scanned,
            "skipped_dirs": result.skipped_dirs,
            "elapsed_ms": elapsed_ms,
        },
    )

    return DirectoryFormatsResponse(
        path=str(directory),
        recursive=recursive,
        formats=sorted(result.counts),
        format_stats=stats,
        total_files=result.total_files,
        total_size_bytes=result.total_size,
        dirs_scanned=result.dirs_scanned,
        skipped_dirs=result.skipped_dirs,
        elapsed_ms=elapsed_ms,
    )


@router.get("/health", summary="Проверка живости")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/api/v1/files/find",
    response_model=FindByFormatResponse,
    summary="Найти файлы по формату",
    description=(
        "Ищет файлы с указанным расширением. Регистр не важен, поддерживаются "
        "синонимы (jpg/jpeg, yml/yaml, tif/tiff, txt/text, htm/html, md/markdown). "
        "Понимает формат в виде `png`, `.PNG`, `*.png`. Скрытые файлы включаются, "
        "симлинки не разыменовываются."
    ),
    responses={
        400: {"description": "Некорректный формат или путь не директория"},
        404: {"description": "Директория не найдена"},
        413: {"description": "Найдено больше MAX_FILES файлов"},
    },
)
async def find_files_by_format_endpoint(
    path: str = Query(..., description="Путь к директории", examples=["C:\\Users\\Public\\Documents"]),
    format: str = Query(..., description="Формат/расширение в любом регистре", examples=["PNG"]),
    recursive: bool = Query(True, description="Обходить вложенные директории"),
    limit: int = Query(1000, ge=1, le=10_000, description="Сколько путей вернуть"),
    offset: int = Query(0, ge=0, le=10_000_000, description="Смещение для пагинации"),
) -> FindByFormatResponse:
    started = time.perf_counter()
    settings = get_settings()

    logger.info(
        "find requested",
        extra={"requested_path": path, "format_raw": format, "recursive": recursive,
               "limit": limit, "offset": offset},
    )

    # 1. Нормализация формата — до обращения к диску, чтобы дешёвая валидация была первой
    try:
        fmt = normalize_format(format)
    except ValueError as exc:
        logger.warning("invalid format", extra={"format_raw": format, "reason": str(exc)})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid format: {format!r}",
        ) from None

    # 2. Валидация пути
    try:
        directory = resolve_directory(path)
    except FileNotFoundError:
        logger.warning("directory not found", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Directory not found: {path}",
        ) from None
    except NotADirectoryError:
        logger.warning("path is not a directory", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Path is not a directory: {path}",
        ) from None
    except PathNotAllowedError:
        logger.warning("path not allowed", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path is outside the allowed roots",
        ) from None

    # 3. Поиск в threadpool (блокирующий I/O)
    try:
        result = await run_in_threadpool(
            find_files_by_format,
            directory,
            fmt,
            recursive=recursive,
            max_depth=settings.max_depth,
            max_files=settings.max_files,
        )
    except RuntimeError as exc:
        logger.warning("too many files", extra={"directory": str(directory), "reason": str(exc)})
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from None
    except Exception:
        logger.exception("find failed", extra={"directory": str(directory), "format": fmt})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to scan directory",
        ) from None

    matches = result.files
    total = len(matches)
    page = matches[offset : offset + limit]
    truncated = offset + len(page) < total
    next_offset = offset + len(page) if truncated else None
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

    logger.info(
        "find completed",
        extra={
            "directory": str(directory),
            "format": fmt,
            "matched_formats": sorted(format_variants(fmt)),
            "recursive": recursive,
            "count": total,
            "returned": len(page),
            "limit": limit,
            "offset": offset,
            "dirs_scanned": result.dirs_scanned,
            "skipped_dirs": result.skipped_dirs,
            "elapsed_ms": elapsed_ms,
        },
    )

    return FindByFormatResponse(
        path=str(directory),
        format=fmt,
        matched_formats=sorted(format_variants(fmt)),
        recursive=recursive,
        count=total,
        returned=len(page),
        limit=limit,
        offset=offset,
        truncated=truncated,
        next_offset=next_offset,
        files=page,
        dirs_scanned=result.dirs_scanned,
        skipped_dirs=result.skipped_dirs,
        elapsed_ms=elapsed_ms,
    )


@router.get(
    "/api/v1/directory/categories",
    response_model=DirectoryCategoriesResponse,
    summary="Форматы файлов в директории, сгруппированные по категориям",
    description=(
        "Принимает те же параметры, что `/api/v1/directory/formats`, и раскладывает "
        "найденные форматы по категориям: изображения, видео, аудио, документы, архивы, "
        "исполняемые файлы и т.д. Справочник категорий — `app/core/categories.py`. "
        "Тип определяется по расширению (содержимое файлов не читается)."
    ),
    responses={
        400: {"description": "Путь не является директорией или запрещён"},
        404: {"description": "Директория не найдена"},
        413: {"description": "Слишком много файлов"},
    },
)
async def get_directory_categories(
    path: str = Query(
        ...,
        description="Путь к директории (абсолютный или относительный)",
        examples=["C:\\Users\\Public"],
    ),
    recursive: bool = Query(True, description="Обходить вложенные директории"),
) -> DirectoryCategoriesResponse:
    started = time.perf_counter()
    settings = get_settings()

    logger.info(
        "categories requested",
        extra={"requested_path": path, "recursive": recursive},
    )

    # 1. Валидация пути — та же логика, что в /directory/formats
    try:
        directory = resolve_directory(path)
    except FileNotFoundError:
        logger.warning("directory not found", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Directory not found: {path}",
        ) from None
    except NotADirectoryError:
        logger.warning("path is not a directory", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Path is not a directory: {path}",
        ) from None
    except PathNotAllowedError:
        logger.warning("path not allowed", extra={"requested_path": path})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path is outside the allowed roots",
        ) from None

    # 2. Один и тот же scan_directory, что и в /directory/formats.
    # Группировка работает поверх готовой статистики — второй обход диска не нужен.
    try:
        result = await run_in_threadpool(
            scan_directory,
            directory,
            recursive=recursive,
            max_depth=settings.max_depth,
        )
    except Exception:
        logger.exception("scan failed", extra={"directory": str(directory)})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to scan directory",
        ) from None

    if result.total_files > settings.max_files:
        logger.warning(
            "too many files",
            extra={"directory": str(directory), "total_files": result.total_files},
        )
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Directory contains too many files (>{settings.max_files})",
        )

    # 3. Классификация: чистая функция поверх ScanResult
    groups = group_by_category(result)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

    # Инвариант «ничего не потеряли» — если справочник противоречив, лучше упасть в лог,
    # чем молча отдать неверные суммы.
    sum_files = sum(g.file_count for g in groups)
    if sum_files != result.total_files:
        logger.error(
            "category grouping lost files",
            extra={"directory": str(directory), "grouped": sum_files,
                   "expected": result.total_files},
        )

    logger.info(
        "categories completed",
        extra={
            "directory": str(directory),
            "recursive": recursive,
            "categories": [g.category for g in groups],
            "categories_count": len(groups),
            "total_formats": len(result.counts),
            "total_files": result.total_files,
            "dirs_scanned": result.dirs_scanned,
            "skipped_dirs": result.skipped_dirs,
            "elapsed_ms": elapsed_ms,
        },
    )

    return DirectoryCategoriesResponse(
        path=str(directory),
        recursive=recursive,
        categories=[
            FormatCategory(
                category=g.category,
                title=g.title,
                formats=g.formats,
                file_count=g.file_count,
                size_bytes=g.size_bytes,
            )
            for g in groups
        ],
        total_categories=len(groups),
        total_formats=len(result.counts),
        total_files=result.total_files,
        total_size_bytes=result.total_size,
        dirs_scanned=result.dirs_scanned,
        skipped_dirs=result.skipped_dirs,
        elapsed_ms=elapsed_ms,
    )


# ─── Реестр контента (SQLite) ───────────────────────────────────────────────

# По ТЗ: для выборки выполняется SQL-запрос, возвращающий id с 1 по 11.
REGISTRY_IDS_SQL = """
    SELECT id
      FROM content_registry
     WHERE id BETWEEN 1 AND 11
     ORDER BY id
"""


@router.get(
    "/api/v1/registry/ids",
    response_model=RegistryIdsResponse,
    summary="id реестра контента с 1 по 11",
)
def registry_ids(db: sqlite3.Connection = Depends(get_db)) -> RegistryIdsResponse:
    """Запрашивает у БД id записей content_registry в диапазоне 1..11."""
    rows = db.execute(REGISTRY_IDS_SQL).fetchall()
    ids = [row["id"] for row in rows]
    logger.info("registry ids selected", extra={"count": len(ids)})
    return RegistryIdsResponse(ids=ids, count=len(ids))


@router.post(
    "/api/v1/registry/files",
    response_model=RegistryFileResponse,
    summary="Добавить файл в реестр по полному пути",
)
def add_registry_file(
    payload: AddFileRequest,
    db: sqlite3.Connection = Depends(get_db),
) -> RegistryFileResponse:
    """Заполняет строку content_registry и возвращает её как она легла в БД.

    Откуда берётся каждый атрибут:
      из запроса  — volume_id, status, notes, comment, with_sha256;
      из файла    — filename, relative_path, extension, media_type, file_size, sha256;
      по умолчанию/недоступно -> null (media_type/file_size/sha256 и др.).
    Файл не найден -> 200 с file_size=null (строка создаётся, это не 404).
    """
    try:
        row = add_file_by_path(
            db,
            payload.path,
            volume_id=payload.volume_id,
            status=payload.status,
            notes=payload.notes,
            comment=payload.comment,
            with_sha256=payload.with_sha256,
        )
    except ValueError as exc:
        # путь не указывает на файл / неизвестный status / не так volume_id
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return RegistryFileResponse(**row)
