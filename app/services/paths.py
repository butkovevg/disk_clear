"""Проверка и нормализация пользовательского пути (path traversal guard)."""

from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings


class PathNotAllowedError(ValueError):
    """Путь вне разрешённых корней."""


def resolve_directory(raw_path: str) -> Path:
    """Приводит путь к абсолютному и проверяет, что это существующая директория.

    :raises FileNotFoundError: путь не существует
    :raises NotADirectoryError: путь существует, но это не директория
    :raises PathNotAllowedError: путь вне ALLOWED_ROOTS
    """
    if not raw_path or not raw_path.strip():
        raise ValueError("path must not be empty")

    path = Path(raw_path).expanduser()
    try:
        # strict=True -> сразу поймаем несуществующий путь, а resolve раскроет .. и симлинки
        path = path.resolve(strict=True)
    except OSError:
        raise FileNotFoundError(f"path does not exist: {raw_path}") from None

    if not path.is_dir():
        raise NotADirectoryError(f"path is not a directory: {raw_path}")

    roots = get_settings().allowed_roots
    if roots and not any(path.is_relative_to(root) for root in roots):
        raise PathNotAllowedError(
            f"path is outside allowed roots: {raw_path}"
        )

    return path
