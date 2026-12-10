"""Сканирование директории: сбор форматов файлов.

Используем os.scandir (в разы быстрее os.walk/glob): он отдаёт тип записи
из кэша readdir и не делает лишних stat-вызовов.
"""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from app.core.categories import (
    CATEGORY_NAMES,
    CATEGORY_NO_EXTENSION,
    OTHER,
    category_order,
    extension_to_category,
)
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


# ─── Поиск файлов по формату ─────────────────────────────────────────────────
# Группы синонимов: любой член группы считается тем же форматом.
EXTENSION_ALIASES: tuple[frozenset[str], ...] = (
    frozenset({"jpg", "jpeg", "jpe", "jfif"}),
    frozenset({"tif", "tiff"}),
    frozenset({"yml", "yaml"}),
    frozenset({"htm", "html"}),
    frozenset({"mpg", "mpeg", "mpe"}),
    frozenset({"mid", "midi"}),
    frozenset({"txt", "text"}),
    frozenset({"md", "markdown"}),
    frozenset({"tga", "icb", "vda", "vst"}),
)


def _alias_map() -> dict[str, set[str]]:
    mapping: dict[str, set[str]] = {}
    for group in EXTENSION_ALIASES:
        for ext in group:
            mapping.setdefault(ext, set()).update(group)
    return mapping


_ALIASES = _alias_map()


def normalize_format(raw: str) -> str:
    """Приводит пользовательский ввод к расширению: '*.PNG' -> 'png'.

    Поддерживает «человеческие» варианты: 'png', '.PNG', '*.png', ' PNG '.
    """
    fmt = (raw or "").strip().lower()
    # убираем glob-мусор, если пользователь по привычке написал *.ext
    while fmt[:1] in {"*", "."}:
        fmt = fmt[1:]
    if not fmt:
        raise ValueError("format must not be empty")
    # 'arch.tar.gz' -> 'gz', как и в detect_format (сравниваем последний суффикс)
    if "/" in fmt or "\\" in fmt:
        raise ValueError(f"format must be an extension, got: {raw!r}")
    return fmt.rsplit(".", 1)[-1]


def format_variants(fmt: str) -> set[str]:
    """Возвращает все расширения, которые считаются этим форматом."""
    if fmt in {NO_EXTENSION, "none"}:
        return {NO_EXTENSION}
    return _ALIASES.get(fmt, {fmt}) | {fmt}


@dataclass(slots=True)
class FindResult:
    files: list[str]
    dirs_scanned: int
    skipped_dirs: int


def find_files_by_format(
    root: Path,
    fmt: str,
    *,
    recursive: bool = True,
    max_depth: int = 64,
    max_files: int = 200_000,
) -> FindResult:
    """Ищет файлы с расширением `fmt` (с учётом синонимов) и возвращает
    отсортированный список абсолютных путей.

    Скрытые файлы и папки включаются; симлинки не разыменовываются
    (защита от циклов и выхода за пределы корня).

    :raises RuntimeError: если найдено больше max_files файлов
    """
    targets = format_variants(fmt)
    found: list[str] = []
    dirs_scanned = 0
    skipped_dirs = 0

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
                            continue  # симлинки, сокеты, fifo
                    except OSError as exc:
                        logger.warning(
                            "skipped entry", extra={"entry_path": entry.path, "reason": str(exc)}
                        )
                        continue

                    if detect_format(entry.name) in targets:
                        found.append(entry.path)  # entry.path уже абсолютный
                        if len(found) > max_files:
                            raise RuntimeError(f"too many matching files (> {max_files})")
        except OSError as exc:
            skipped_dirs += 1
            logger.warning("cannot read directory", extra={"dir_path": current, "reason": str(exc)})

    found.sort()
    return FindResult(files=found, dirs_scanned=dirs_scanned, skipped_dirs=skipped_dirs)


# ─── Группировка форматов по категориям ──────────────────────────────────────
@dataclass(slots=True)
class CategoryGroup:
    category: str
    title: str
    formats: list[str]          # отсортированы
    file_count: int
    size_bytes: int


def group_by_category(result: ScanResult) -> list[CategoryGroup]:
    """Раскладывает результат scan_directory по категориям из app/core/categories.py.

    Работает поверх уже собранной статистики: второй обход диска не нужен.

    Инварианты:
    * каждое расширение попадает ровно в одну категорию;
    * сумма file_count по категориям == result.total_files;
    * пустые категории в результат не включаются.
    """
    ext_to_cat = extension_to_category()

    buckets: dict[str, list[str]] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    sizes: dict[str, int] = defaultdict(int)

    for fmt, count in result.counts.items():
        if fmt == NO_EXTENSION:                 # "(none)" из detect_format
            category = CATEGORY_NO_EXTENSION
        else:
            category = ext_to_cat.get(fmt, OTHER)

        buckets[category].append(fmt)
        counts[category] += count
        sizes[category] += result.sizes.get(fmt, 0)

    groups = [
        CategoryGroup(
            category=category,
            title=CATEGORY_NAMES.get(category, category),
            formats=sorted(buckets[category]),
            file_count=counts[category],
            size_bytes=sizes[category],
        )
        for category in category_order()
        if buckets.get(category)
    ]

    # страховка: если в справочник добавили категорию, но забыли имя — не теряем файлы
    for category in buckets:
        if category not in CATEGORY_NAMES:
            groups.append(
                CategoryGroup(category, category, sorted(buckets[category]),
                              counts[category], sizes[category])
            )

    return groups
