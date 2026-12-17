"""Конфигурация приложения (12-factor, через переменные окружения)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path


def _split_paths(raw: str) -> list[Path]:
    return [Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p.strip()]


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True, slots=True)
class Settings:
    app_name: str = "file-formats-api"
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    # LOG_JSON=0 -> человекочитаемый формат (удобно локально), по умолчанию JSON
    log_json: bool = os.getenv("LOG_JSON", "1") not in {"0", "false", "False"}
    # Цвета: auto (только в терминале) | always (всегда) | never (никогда).
    # NO_COLOR=1 — общепринятый способ отключить (см. no-color.org).
    log_color: str = os.getenv("LOG_COLOR", "auto").strip().lower()

    # Белый список корней: путь из запроса обязан лежать внутри одного из них.
    # Пусто -> ограничения нет (удобно локально, но НЕ безопасно в проде).
    allowed_roots: list[Path] = field(
        default_factory=lambda: _split_paths(os.getenv("ALLOWED_ROOTS", ""))
    )

    # Защита от DoS: лимит просматриваемых файлов и максимальная глубина обхода
    max_files: int = _int_env("MAX_FILES", 200_000)
    max_depth: int = _int_env("MAX_DEPTH", 64)

    # SQLite: реестр контента. Недостающие папки создаются автоматически.
    db_path: str = os.getenv("DB_PATH", "catalog.db")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
