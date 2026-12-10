"""Эндпоинты."""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.log_config import get_logger
from app.schemas import DirectoryFormatsResponse, FormatStat
from app.services.paths import PathNotAllowedError, resolve_directory
from app.services.scanner import scan_directory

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
