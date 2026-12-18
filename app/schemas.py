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


class FindByFormatResponse(BaseModel):
    """Результат поиска файлов по формату."""

    path: str = Field(description="Абсолютный путь просканированной директории")
    format: str = Field(description="Запрошенный формат в нормализованном виде (нижний регистр)")
    matched_formats: list[str] = Field(
        description="Какие расширения считались совпадением (синонимы), например ['jfif','jpe','jpeg','jpg']"
    )
    recursive: bool = Field(description="Обходились ли поддиректории")
    count: int = Field(description="ВСЕГО найденных файлов (не зависит от limit/offset)")
    returned: int = Field(description="Сколько путей в этом ответе")
    limit: int = Field(description="Размер страницы")
    offset: int = Field(description="Смещение страницы")
    truncated: bool = Field(description="true, если в ответе не все найденные файлы (count > offset + returned)")
    next_offset: int | None = Field(
        default=None, description="offset для следующей страницы; null, если файлов больше нет"
    )
    files: list[str] = Field(description="Абсолютные пути найденных файлов (по возрастанию)")
    dirs_scanned: int = Field(description="Сколько директорий просмотрено (диагностика)")
    skipped_dirs: int = Field(description="Сколько директорий пропущено из-за ошибок доступа")
    elapsed_ms: float = Field(description="Время выполнения в миллисекундах")


class FormatCategory(BaseModel):
    """Одна категория форматов."""

    category: str = Field(description="Машинное имя: images, video, archives, executables, other…")
    title: str = Field(description="Человекочитаемое название: «Изображения», «Архивы и сжатые данные»")
    formats: list[str] = Field(description="Форматы этой категории (по возрастанию)")
    file_count: int = Field(description="Сколько файлов в категории")
    size_bytes: int = Field(description="Суммарный размер файлов категории в байтах")


class DirectoryCategoriesResponse(BaseModel):
    """Форматы директории, сгруппированные по категориям."""

    path: str = Field(description="Абсолютный путь просканированной директории")
    recursive: bool = Field(description="Обходились ли поддиректории")
    categories: list[FormatCategory] = Field(
        description="Только непустые категории, в фиксированном порядке"
    )
    total_categories: int = Field(description="Сколько категорий получилось (len(categories))")
    total_formats: int = Field(description="Сколько уникальных форматов найдено")
    total_files: int = Field(description="Всего файлов; равно сумме file_count по категориям")
    total_size_bytes: int = Field(description="Суммарный размер; равен сумме size_bytes")
    dirs_scanned: int = Field(description="Сколько директорий просмотрено")
    skipped_dirs: int = Field(description="Сколько директорий пропущено из-за ошибок доступа")
    elapsed_ms: float = Field(description="Время выполнения в миллисекундах")


class RegistryIdsResponse(BaseModel):
    """id записей реестра контента: SQL-выборка диапазона 1..11 (по ТЗ)."""

    ids: list[int] = Field(description="id по возрастанию, каждый в диапазоне 1..11")
    count: int = Field(description="Сколько id вернулось (0..11)")


class AddFileRequest(BaseModel):
    """Тело POST /api/v1/registry/files: путь к файлу + атрибуты строки."""

    path: str = Field(description="Полный путь к файлу (на сервере)")
    volume_id: int = Field(default=1, description="На каком диске; справочника дисков пока нет")
    status: str = Field(
        default="UNPROCESSED",
        description="UNPROCESSED | ARCHIVED | BLACKLISTED | QUARANTINE | DUPLICATE_SIMILAR | DOCUMENTS",
    )
    notes: str | None = Field(default=None, description="Свободная заметка")
    comment: str | None = Field(default=None, description="Комментарий")
    with_sha256: bool = Field(default=True, description="Считать ли sha256 (чтение файла)")


class RegistryFileResponse(BaseModel):
    """Строка content_registry как она легла в БД (все 15 колонок из ТЗ)."""

    id: int = Field(description="Автоинкрементный id")
    volume_id: int = Field(description="Диск из запроса")
    relative_path: str = Field(description="Родительский каталог файла")
    filename: str = Field(description="Имя файла как есть (регистр сохраняется)")
    extension: str = Field(description="Расширение: нижний регистр без точки; '' — нет расширения")
    media_type: str | None = Field(description="PHOTO | VIDEO | RAW; null — расширение неизвестно")
    file_size: int | None = Field(description="Байты из stat(); null — файл не найден/не читается")
    sha256: str | None = Field(description="64 hex; null — нет файла/доступа или with_sha256=false")
    pixel_sha256: str | None = Field(description="null: требует декодирования изображения")
    phash: int | None = Field(description="null: требует декодирования изображения")
    dhash: int | None = Field(description="null: требует декодирования изображения")
    status: str = Field(description="Статус решения (нормализован в верхний регистр)")
    notes: str | None = Field(description="Из запроса")
    comment: str | None = Field(description="Из запроса")
    mt: str | None = Field(description="null: семантика поля в ТЗ не раскрыта")
