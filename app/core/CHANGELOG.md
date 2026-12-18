# Changelog — что и в каких файлах менялось

Формат: дата · задача · список файлов с сутью правок.
Дальше каждое изменение фиксируется здесь и дублируется в ответе.

---

## 2026-12-10

### 1. Первая версия: эндпоинт «форматы файлов в директории» + логирование

| Файл | Изменение |
|---|---|
| `app/main.py` | создан. `create_app()`, middleware с `request_id` (ContextVar), access-log, перехват необработанных исключений → 500 с `request_id` |
| `app/core/log_config.py` | создан. JSON/текстовый форматтер, `RequestIdFilter`, `get_logger`, `setup_logging` |
| `app/core/config.py` | создан. Настройки из env: `ALLOWED_ROOTS`, `MAX_FILES`, `MAX_DEPTH`, `LOG_LEVEL`, `LOG_JSON` |
| `app/schemas.py` | создан. `FormatStat`, `DirectoryFormatsResponse` |
| `app/api/routes.py` | создан. `GET /api/v1/directory/formats`, `GET /health` |
| `app/services/scanner.py` | создан. `detect_format`, `scan_directory` на `os.scandir` |
| `app/services/paths.py` | создан. `resolve_directory` — `resolve(strict=True)` + проверка `ALLOWED_ROOTS` |
| `tests/test_api.py`, `tests/make_fixtures.py` | созданы. 11 тестов + генератор фикстур |
| `requirements.txt`, `README.md` | созданы |

### 2. Баг: `AttributeError: module 'logging' has no attribute 'Filter'`

| Файл | Изменение |
|---|---|
| `app/core/logging.py` → `app/core/log_config.py` | **переименован**: top-level имя `logging` затеняло stdlib |
| `app/api/routes.py`, `app/main.py`, `app/services/scanner.py` | импорты переведены на `app.core.log_config` |
| `tools/check_shadowing.py` | создан. Ищет файлы, чьи имена совпадают с модулями stdlib; `exit 1` для CI |
| `README.md` | раздел «Частая ошибка: модуль затмевает stdlib» |

### 3. Баг: `ModuleNotFoundError: No module named 'app'`

| Файл | Изменение |
|---|---|
| `run.py` | создан. Точка входа, не зависящая от Working directory в PyCharm |
| `app/main.py` | добавлен блок `if __name__ == "__main__"` → `python -m app.main` |
| `.env.example` | создан |
| `STRUCTURE.md` | создан. Дерево проекта + правила, из-за которых падало |
| `README.md` | раздел «Частая ошибка №2», ссылка на `STRUCTURE.md` |

### 4. Цвета логирования по уровням

| Файл | Изменение |
|---|---|
| `app/core/log_config.py` | `Btn` (ANSI), `LEVEL_COLORS`, `color_for_level`, `ColoredTextFormatter`, `JsonFormatter(color=...)`, `supports_color` (`LOG_COLOR`/`NO_COLOR`/`FORCE_COLOR`/`TERM`), `SafeStreamHandler` (глушит `BrokenPipeError`) |
| `app/core/config.py` | добавлен `log_color` (`LOG_COLOR`, по умолчанию `auto`) |
| `app/main.py` | `setup_logging(...)` получает `color` из настроек |
| `tools/demo_colors.py` | создан. Демонстрация всех уровней |
| `.env.example`, `README.md` | `LOG_COLOR`, раздел «Цвета логирования по уровням» |
| `tests/test_api.py` | +7 тестов на цвета, приоритет флагов, валидность JSON |

### 5. Новый метод: поиск файлов по формату

| Файл | Изменение |
|---|---|
| `app/services/scanner.py` | `EXTENSION_ALIASES`, `normalize_format`, `format_variants`, `FindResult`, `find_files_by_format` |
| `app/schemas.py` | `FindByFormatResponse` (count/returned/limit/offset/truncated/next_offset) |
| `app/api/routes.py` | `GET /api/v1/files/find` |
| `tests/make_fixtures.py` | добавлены `.JPEG`, `.TIFF`, `.yml`, `.yaml`, `.hidden/hidden.png` |
| `tests/test_api.py` | +9 тестов: регистр, синонимы, пагинация, пустой результат, ошибки |
| `README.md` | раздел «2. Поиск файлов по формату» |

### 6. Новый метод: форматы по категориям

| Файл | Изменение |
|---|---|
| `app/core/categories.py` | создан. `CATEGORY_NAMES` (18 категорий), `CATEGORY_EXTENSIONS` (245 расширений), `extension_to_category`, `find_conflicts`, `validate_catalog`, безопасная сборка карты через `lru_cache` |
| `app/services/scanner.py` | `CategoryGroup`, `group_by_category` (поверх `ScanResult`, без второго обхода диска) |
| `app/schemas.py` | `FormatCategory`, `DirectoryCategoriesResponse` |
| `app/api/routes.py` | `GET /api/v1/directory/categories` |
| `tests/test_api.py` | +8 тестов: консистентность справочника, инварианты сумм, `no_extension` vs `other`, дубль не роняет приложение |
| `README.md` | раздел «3. Форматы по категориям» |
| `CHANGELOG.md` | создан (этот файл) |

### 7. База данных: реестр контента (SQLite)

Схема сделана по новому ТЗ (упрощена относительно черновика на 5 таблиц): одна таблица
`content_registry`, одна строка = один физический файл. В репозиторий черновик не попал.
Плюс докоммичено недостающее из блока 3: коммит `add log_color config + запуск python -m app.main`.

| Файл | Изменение |
|---|---|
| `migrations/001_init.sql` | создан. Таблица `content_registry` (15 колонок как в ТЗ), CHECK на `media_type` и `status`, `PRAGMA user_version = 1` |
| `app/db/connection.py` | создан. `connect` (WAL, `check_same_thread=False`), `apply_migrations`, `init_db`, `get_db` (зависимость FastAPI), `normalize_enum`, `normalize_extension` |
| `app/db/registry.py` | создан. `insert_record()` — одна запись за вызов, нормализация до записи, возврат id |
| `app/db/hashing.py` | создан. `to_db_signed`/`from_db_signed`/`hamming_distance` — 64-битные `phash`/`dhash` в signed INTEGER |
| `app/db/init_db.py` | создан. CLI `python -m app.db.init_db --db ... [--check]` |
| `app/db/__init__.py` | создан. Реэкспорт API слоя |
| `app/api/routes.py` | `GET /api/v1/registry/ids` + константа `REGISTRY_IDS_SQL` (`id BETWEEN 1 AND 11`) |
| `app/schemas.py` | `RegistryIdsResponse {ids, count}` |
| `app/core/config.py` | `db_path` (env `DB_PATH`, по умолчанию `catalog.db`) |
| `.env.example` | `DB_PATH=catalog.db` |
| `.gitignore` | `*.db`, `__pycache__/`, `.pytest_cache/`, `uploads/`, `disk_clear.zip`, `.env` |
| `tests/test_schema.py` | создан. 24 теста: колонки как в ТЗ, CHECK, NOT NULL, автоинкремент, `insert_record` |
| `tests/test_hashing.py` | создан. 10 тестов: round-trip, OverflowError/REAL, Хэмминг |
| `tests/test_registry_api.py` | создан. 6 тестов эндпоинта (пусто / 11 записей / 15 → обрезка) |
| `docs_db.md` | создан (переписан под новую схему) |
| `README.md` | раздел «База данных», строка `DB_PATH`, строки в «Что внутри» |

### 8. docs: команды для Windows / PowerShell

| Файл | Изменение |
|---|---|
| `README.md` | примечание: `<` не работает в PowerShell; альтернативы `Get-Content ... \| sqlite3` и `python -m app.db.init_db` |
| `docs_db.md` | блок «Создание БД» дополнен PowerShell-вариантом и диагностикой ошибки `No module named app.db.init_db` |
| `CHANGELOG.md` | этот блок |

### 9. add_file_by_path: строка реестра по пути к файлу

| Файл | Изменение |
|---|---|
| `migrations/002_nullable_columns.sql` | создан. `media_type` и `file_size` допускают NULL (пересоздание таблицы, т.к. SQLite не умеет DROP NOT NULL); `user_version = 2` |
| `app/db/connection.py` | `SCHEMA_VERSION = 2` |
| `app/db/registry.py` | `+ add_file_by_path()`: filename/relative_path/extension из пути, media_type по расширению (RAW-набор → RAW, images → PHOTO, video → VIDEO), file_size из stat, sha256 чтением; недоступное → None; логи DEBUG/INFO/WARNING/ERROR; `insert_record()`: `file_size`/`media_type` теперь опциональны |
| `tests/test_add_file.py` | создан. 16 тестов: существующий/отсутствующий/директория, RAW/видео/нет расширения/неизвестное, kwargs, `with_sha256=False`, ValueError, ERROR в логах, DEBUG-детали |
| `tests/test_schema.py` | NOT NULL-тесты приведены к 002 (`media_type`/`file_size` nullable), `user_version = 2` |
| `docs_db.md` | секция «Добавление файла по пути»: таблицы параметров, полей, уровней логирования |
| `README.md` | пункт про `add_file_by_path` |
| `CHANGELOG.md` | этот блок |

### 10. POST /api/v1/registry/files: метод API для добавления записи

| Файл | Изменение |
|---|---|
| `app/schemas.py` | `+ AddFileRequest` (path обязателен; volume_id, status, notes, comment, with_sha256 — со значениями по умолчанию), `+ RegistryFileResponse` (все 15 колонок строки) |
| `app/api/routes.py` | `+ POST /api/v1/registry/files`: вызывает `add_file_by_path`, `ValueError` → 400, ответ — строка как легла в БД |
| `tests/test_registry_api.py` | +8 тестов: заполнение атрибутов, файл не найден → 200 с null, нормализация status, 400/422, ответ == строка в БД |
| `README.md` | curl-пример POST, описание заполнения атрибутов и кодов |
| `docs_db.md` | секция «Эндпоинты»: POST, таблица «откуда берётся каждый атрибут», таблица кодов |
| `CHANGELOG.md` | этот блок |

---

## Текущее состояние

```
app/
├── main.py                  middleware, создание приложения
├── schemas.py               все Pydantic-модели ответов
├── api/routes.py            4 эндпоинта + /health
├── core/
│   ├── config.py            настройки из env (в т.ч. DB_PATH)
│   ├── log_config.py        логирование + цвета
│   └── categories.py        справочник категорий форматов
├── db/
│   ├── connection.py        connect/миграции/get_db
│   ├── registry.py          insert_record(), add_file_by_path()
│   ├── hashing.py           phash/dhash как signed INTEGER
│   └── init_db.py           CLI инициализации БД
└── services/
    ├── paths.py             валидация пути
    └── scanner.py           обход диска: формат, поиск, группировка
migrations/ 001, 002        схема content_registry + nullable-миграция
tests/     test_api.py, test_schema.py, test_hashing.py, test_registry_api.py, make_fixtures.py
tools/     check_shadowing.py, demo_colors.py
```

Тесты: **103 passed**. Эндпоинты:

| Метод | Назначение |
|---|---|
| `GET /api/v1/directory/formats` | все форматы в директории + статистика |
| `GET /api/v1/files/find` | файлы по одному формату, пути + пагинация |
| `GET /api/v1/directory/categories` | те же форматы, но по категориям |
| `GET /api/v1/registry/ids` | SQL-выборка id с 1 по 11 из реестра контента |
| `POST /api/v1/registry/files` | добавить запись в реестр по пути файла |
| `GET /health` | живость |
