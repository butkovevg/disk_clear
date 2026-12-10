# File Formats API (FastAPI)

`GET /api/v1/directory/formats?path=<директория>` — возвращает форматы (расширения) файлов, найденных в директории, со статистикой по каждому.

## Запуск

```bash
pip install -r requirements.txt

#app.main:app — это буквально <папка>.<файл>:<переменная>
uvicorn app.main:app --reload --port 8000
# Swagger UI: http://127.0.0.1:8000/docs
```

Переменные окружения:

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `ALLOWED_ROOTS` | пусто | Список корней через `:` (`/data:/var/log`). Путь вне корней → 400. Пусто = без ограничений (только для локальной разработки!) |
| `MAX_FILES` | `200000` | Больше файлов → 413 |
| `MAX_DEPTH` | `64` | Максимальная глубина обхода |
| `LOG_LEVEL` | `INFO` | Уровень логирования |
| `LOG_JSON` | `1` | `0` → человекочитаемый формат логов |

## Пример

```bash
curl "http://127.0.0.1:8000/api/v1/directory/formats?path=/var/log&recursive=false"
```

```json
{
  "path": "/home/user/sample_dir",
  "recursive": true,
  "formats": ["(none)", "csv", "gz", "jpg", "log", "pdf", "py", "txt"],
  "format_stats": [
    {"format": "csv", "count": 2, "size_bytes": 900},
    {"format": "pdf", "count": 1, "size_bytes": 1200}
  ],
  "total_files": 10,
  "total_size_bytes": 8150,
  "dirs_scanned": 4,
  "skipped_dirs": 0,
  "elapsed_ms": 2.35
}
```

Параметры: `path` (обязательный), `recursive` (по умолчанию `true`).
Коды ответа: `200`, `400` (не директория / путь запрещён), `404` (нет пути), `413` (слишком много файлов), `500`.

## Что внутри

| Файл | Роль |
|---|---|
| `app/api/routes.py` | сам эндпоинт: валидация → `run_in_threadpool(scan)` → ответ |
| `app/services/scanner.py` | обход на `os.scandir` (быстрее `os.walk`: тип записи из кэша readdir, без лишних `stat`) |
| `app/services/paths.py` | `resolve(strict=True)` + проверка `is_relative_to(ALLOWED_ROOTS)` — защита от path traversal |
| `app/core/logging.py` | JSON-логгер + `ContextVar` с `request_id` |
| `app/main.py` | middleware: `request_id`, access-log, обработка необработанных исключений |

Решения, которые важны на практике:

- **Не блокируем event loop.** Обход диска — синхронный syscall-тяжёлый код, поэтому он уходит в threadpool через `run_in_threadpool`. `async def` с `os.walk` внутри повесил бы весь сервер на большом дереве.
- **`os.scandir` вместо `os.walk`/`glob`.** На деревьях в десятки тысяч файлов разница в разы.
- **Устойчивость к ошибкам.** Нечитаемая поддиректория или исчезнувший файл не роняют скан: пишем `warning` и считаем в `skipped_dirs`.
- **Симлинки не разыменовываются** (`follow_symlinks=False`) — иначе можно уйти в цикл или за пределы разрешённого корня.
- **Нормализация форматов:** `DATA2.CSV` → `csv`, `archive.tar.gz` → `gz` (последний суффикс), `README`/`.gitignore` → `(none)`.

### Логирование

Каждая запись — одна JSON-строка, `request_id` подставляется автоматически из контекста, так что записи одного запроса склеиваются. `X-Request-ID` из входящего запроса переиспользуется, иначе генерируется; он же возвращается в заголовке ответа — удобно для трассировки.

```json
{"ts":"2026-12-10T07:52:47.757Z","level":"INFO","logger":"app.api.routes","request_id":"fad9308899444366","message":"scan requested","requested_path":"/home/user/sample_dir","recursive":false}
{"ts":"2026-12-10T07:52:47.760Z","level":"INFO","logger":"app.api.routes","request_id":"fad9308899444366","message":"scan completed","directory":"/home/user/sample_dir","total_files":7,"formats_count":5,"dirs_scanned":1,"skipped_dirs":0,"elapsed_ms":2.35}
{"ts":"2026-12-10T07:52:47.760Z","level":"INFO","logger":"app.request","request_id":"fad9308899444366","message":"request finished","http_method":"GET","http_path":"/api/v1/directory/formats","http_status":200,"elapsed_ms":3.12,"client_ip":"testclient"}
```

`logger.exception(...)` в middleware логирует трейсбек и возвращает клиенту `{"detail": "Internal Server Error", "request_id": "..."}` — по id можно найти полный стек в логах, не отдавая наружу внутренности.

## Тесты

```bash
python -m tests.make_fixtures   # создаёт sample_dir с файлами разных форматов
python -m pytest -q             # 11 passed
```

Покрыто: рекурсивный/нерекурсивный обход, регистр расширений, двойные расширения, файлы без расширения, 404, «путь — это файл», блокировка path traversal через `ALLOWED_ROOTS`, `/health`.

## Возможные доработки

- Кэш (`cachetools`/Redis) по ключу `(путь, recursive, mtime)` — если эндпоинт дёргают часто по тем же директориям.
- Стриминг результата при очень больших деревьях.
- Аутентификация (API-key / OAuth) — сейчас эндпоинт открыт.
