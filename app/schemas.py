"""Pydantic-схемы запроса и ответа."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FormatStat(BaseModel):
    """Статистика по одному расширению."""

    format: str = Field(description="Расширение в нижнем регистре, без точки; '(none)' — без расширения")
    count: int = Field(description="Сколько файлов с таким расширением найдено")
    size_bytes: int = Field(description="Суммарный размер этих файлов в байтах")


class DirectoryFormatsResponse(BaseModel):
    path: str = Field(description="Абсолютный нормализованный путь, который был просканирован")
    recursive: bool = Field(description="Обходились ли поддиректории")
    formats: list[str] = Field(description="Уникальные форматы файлов (по возрастанию)")
    format_stats: list[FormatStat] = Field(description="Детализация: количество и объём по каждому формату")
    total_files: int = Field(description="Всего файлов (без директорий)")
    total_size_bytes: int = Field(description="Суммарный размер всех файлов в байтах")
    dirs_scanned: int = Field(description="Сколько директорий просмотрено")
    skipped_dirs: int = Field(description="Сколько директорий пропущено из-за ошибок доступа")
    elapsed_ms: float = Field(description="Время выполнения в миллисекундах")
