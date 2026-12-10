"""Сканирование директории: сбор форматов файлов.

Используем os.scandir (в разы быстрее os.walk/glob): он отдаёт тип записи
из кэша readdir и не делает лишних stat-вызовов.
"""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from app.core.log_config import get_logger

logger = get_logger(__name__)

NO_EXTENSION = "(none)"


@dataclass(slots=True)
class ScanResult:
    counts: dict[str, int]
    sizes: dict[str, int]
    total_files: int
    total_size: int
    dirs_scanned: int
    skipped_dirs: int


def detect_format(name: str) -> str:
    """Возвращает расширение в нижнем регистре без точки.

    Берём последний суффикс: report.tar.gz -> gz.
    Файлы вроде .gitignore и Dockerfile -> (none).
    """
    suffix = Path(name).suffix
    if not suffix:
        return NO_EXTENSION
    return suffix.lstrip(".").lower() or NO_EXTENSION


def scan_directory(root: Path, *, recursive: bool = True, max_depth: int = 64) -> ScanResult:
    """Обходит директорию и агрегирует форматы файлов.

    Блокирующая функция — вызывать через run_in_threadpool.
    """
    counts: dict[str, int] = defaultdict(int)
    sizes: dict[str, int] = defaultdict(int)
    total_files = 0
    total_size = 0
    dirs_scanned = 0
    skipped_dirs = 0

    # стек: (путь, глубина)
    stack: list[tuple[str, int]] = [(os.fspath(root), 0)]

    while stack:
        current, depth = stack.pop()
        dirs_scanned += 1

        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if recursive and depth < max_depth:
                                stack.append((entry.path, depth + 1))
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue  # симлинки, сокеты, fifo — не считаем

                        fmt = detect_format(entry.name)
                        size = entry.stat(follow_symlinks=False).st_size
                    except OSError as exc:
                        # файл исчез/нет доступа — не роняем весь скан
                        logger.warning(
                            "skipped entry", extra={"entry_path": entry.path, "reason": str(exc)}
                        )
                        continue

                    counts[fmt] += 1
                    sizes[fmt] += size
                    total_files += 1
                    total_size += size
        except OSError as exc:
            skipped_dirs += 1
            logger.warning(
                "cannot read directory",
                extra={"dir_path": current, "reason": str(exc)},
            )

    return ScanResult(
        counts=dict(counts),
        sizes=dict(sizes),
        total_files=total_files,
        total_size=total_size,
        dirs_scanned=dirs_scanned,
        skipped_dirs=skipped_dirs,
    )
