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

---

## Текущее состояние

```
app/
├── main.py                  middleware, создание приложения
├── schemas.py               все Pydantic-модели ответов
├── api/routes.py            3 эндпоинта + /health
├── core/
│   ├── config.py            настройки из env
│   ├── log_config.py        логирование + цвета
│   └── categories.py        справочник категорий форматов
└── services/
    ├── paths.py             валидация пути
    └── scanner.py           обход диска: формат, поиск, группировка
tests/     test_api.py (36 тестов), make_fixtures.py
tools/     check_shadowing.py, demo_colors.py
```

Тесты: **36 passed**. Эндпоинты:

| Метод | Назначение |
|---|---|
| `GET /api/v1/directory/formats` | все форматы в директории + статистика |
| `GET /api/v1/files/find` | файлы по одному формату, пути + пагинация |
| `GET /api/v1/directory/categories` | те же форматы, но по категориям |
| `GET /health` | живость |
