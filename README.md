# File Formats API (FastAPI)

`GET /api/v1/directory/formats?path=<директория>` — возвращает форматы (расширения) файлов, найденных в директории, со статистикой по каждому.

## Запуск

Структура папок и файлов — в [STRUCTURE.md](STRUCTURE.md).

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000   # из корня проекта!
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
| `DB_PATH` | `catalog.db` | Путь к SQLite-реестру контента (создаётся автоматически) |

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

## 2. Поиск файлов по формату

`GET /api/v1/files/find?path=<директория>&format=<формат>`

Возвращает количество найденных файлов и список их абсолютных путей.

| Параметр | Обяз. | По умолчанию | Описание |
|---|---|---|---|
| `path` | да | — | Путь к директории |
| `format` | да | — | Расширение в **любом регистре**: `png`, `.PNG`, `*.Png`, ` yml ` |
| `recursive` | нет | `true` | Обходить поддиректории |
| `limit` | нет | `1000` | Сколько путей вернуть (1…10000) |
| `offset` | нет | `0` | Смещение для пагинации |

```bash
curl "http://127.0.0.1:8000/api/v1/files/find?path=/var/log&format=LOG"
```

```json
{
  "path": "/home/user/sample_dir",
  "format": "jpg",
  "matched_formats": ["jfif", "jpe", "jpeg", "jpg"],
  "recursive": true,
  "count": 3,
  "returned": 3,
  "limit": 1000,
  "offset": 0,
  "truncated": false,
  "next_offset": null,
  "files": [
    "/home/user/sample_dir/pics/cat.JPEG",
    "/home/user/sample_dir/pics/dog.jpg",
    "/home/user/sample_dir/sub/photo.JPG"
  ],
  "dirs_scanned": 7,
  "skipped_dirs": 0,
  "elapsed_ms": 13.32
}
```

Поведение, согласованное заранее:

- **Регистр не важен**, формат нормализуется: `PNG`, `.png`, `*.PNG` → `png`.
- **Синонимы** считаются одним форматом, исходные расширения видны в `matched_formats`:
  `jpg ↔ jpeg ↔ jpe ↔ jfif`, `tif ↔ tiff`, `yml ↔ yaml`, `txt ↔ text`, `htm ↔ html`, `md ↔ markdown`, `mpg ↔ mpeg ↔ mpe`, `mid ↔ midi`.
- **Скрытые файлы и папки включаются** (`.hidden/config.png` попадёт в результат).
- **Симлинки не разыменовываются** — защита от циклов и выхода за `ALLOWED_ROOTS`.
- **Пагинация:** `count` — всегда полное число найденных, `files` — не больше `limit`. Продолжение: `offset=<next_offset>`, пока `next_offset != null`.
- Сортировка — по возрастанию пути, поэтому страницы не пересекаются и не «съезжают».

Коды ответа: `200` (в том числе при 0 совпадений — пустой `files`), `400` (некорректный формат / путь не директория / путь вне `ALLOWED_ROOTS`), `404` (нет директории), `413` (совпадений больше `MAX_FILES`), `422` (невалидный `limit`/`offset`).

## 3. Форматы по категориям

`GET /api/v1/directory/categories?path=<директория>&recursive=true`

Принимает **те же параметры**, что `/api/v1/directory/formats`, и работает поверх того же
`scan_directory` — второго обхода диска нет, группировка это чистая функция над готовой статистикой.

```bash
curl "http://127.0.0.1:8000/api/v1/directory/categories?path=C:\Users\Public"
```

```json
{
  "path": "/home/user/sample_dir",
  "recursive": true,
  "categories": [
    {"category": "images", "title": "Изображения", "formats": ["jpeg", "jpg", "png", "tiff"],
     "file_count": 5, "size_bytes": 6430},
    {"category": "documents", "title": "Документы", "formats": ["pdf", "txt"],
     "file_count": 2, "size_bytes": 1500},
    {"category": "spreadsheets", "title": "Таблицы", "formats": ["csv"],
     "file_count": 2, "size_bytes": 900},
    {"category": "archives", "title": "Архивы и сжатые данные", "formats": ["gz"],
     "file_count": 1, "size_bytes": 5000},
    {"category": "code", "title": "Исходный код и скрипты", "formats": ["py"],
     "file_count": 1, "size_bytes": 700},
    {"category": "data", "title": "Данные и конфиги", "formats": ["log", "yaml", "yml"],
     "file_count": 3, "size_bytes": 150},
    {"category": "no_extension", "title": "Без расширения", "formats": ["(none)"],
     "file_count": 2, "size_bytes": 30}
  ],
  "total_categories": 7,
  "total_formats": 13,
  "total_files": 16,
  "total_size_bytes": 14710,
  "dirs_scanned": 7,
  "skipped_dirs": 0,
  "elapsed_ms": 4.1
}
```

Как это устроено:

- **Справочник категорий — `app/core/categories.py`**, единственное место для правок. Категории:
  `images`, `video`, `audio`, `documents`, `spreadsheets`, `presentations`, `ebooks`,
  `archives`, `executables`, `code`, `web`, `data`, `fonts`, `databases`, `disk_images`,
  `cad_3d`, `no_extension`, `other` (240 расширений).
- **Пустые категории не попадают в ответ** — иначе на любой папке получаешь 18 блоков, где 15 пустых.
- **`no_extension` и `other` разделены**: файлы без расширения (`README`, `.gitignore`) — не то же
  самое, что незнакомое расширение (`.qqq`).
- **Тип определяется только по расширению** (по вашему выбору) — содержимое файлов не читается,
  поэтому переименованный `photo.jpg.txt` попадёт в `documents`. Быстро, но не защищено от подделки.
- **Инварианты**: `total_files` == сумма `file_count` по категориям, `total_size_bytes` == сумма
  `size_bytes`, каждый формат ровно в одной категории. Это проверяется тестами, а на бою при
  расхождении в лог пишется `error` — молча отдавать неверные суммы хуже, чем шуметь.
- **`validate_catalog()`** (вызывается в тестах) падает на дублях в справочнике, а на бою дубль
  не роняет приложение: побеждает первое вхождение, конфликт пишется в лог `warning` и виден через
  `find_conflicts()`. Это важно — раньше дубль ломал импорт и **все** эндпоинты сразу.
  Валидатор уже поймал две реальные коллизии: `.ts` (TypeScript vs MPEG-TS → отдан `code`) и
  `.obj` (объектный файл компилятора vs 3D-модель Wavefront → оставлен в `cad_3d`).
  Все неоднозначности выписаны комментарием в `categories.py` — меняются одной строкой.

## База данных: реестр контента (SQLite)

`GET /api/v1/registry/ids` — выполняет SQL-запрос к таблице `content_registry` и возвращает
**id с 1 по 11**. Путь к БД задаётся `DB_PATH` (по умолчанию `catalog.db`), схема применяется
автоматически при первом обращении.

```bash
curl http://127.0.0.1:8000/api/v1/registry/ids
```

```json
{ "ids": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "count": 11 }
```

- **Схема** — `migrations/001_init.sql`: `id`, `volume_id`, путь, имя, расширение, `media_type`
  (`PHOTO`/`VIDEO`/`RAW`), размер, хэши (`sha256`, `pixel_sha256`, `phash`, `dhash`),
  `status`, `notes`, `comment`, `mt`. CHECK-ограничения держат enum-значения.
- **Вставка записи** — `app/db/registry.py::insert_record()`: одна запись за вызов,
  нормализация до записи (регистр enum, `.JPG` → `jpg`), возврат `id`.
- **`phash`/`dhash` — 64 бита**: хранятся через `to_db_signed` (`app/db/hashing.py`),
  иначе SQLite молча отдаёт REAL и теряет младшие биты.
- **Добавление через API** — `POST /api/v1/registry/files`:

  ```bash
  curl -X POST http://127.0.0.1:8000/api/v1/registry/files \
       -H "Content-Type: application/json" \
       -d '{"path": "C:\\DCIM\\100PHOTO\\IMG_0001.JPG", "volume_id": 1, "status": "UNPROCESSED"}'
  ```

  Заполнение атрибутов: **из запроса** — `volume_id`, `status`, `notes`, `comment`;
  **из файла** — `filename`, `relative_path`, `extension`, `media_type`, `file_size`, `sha256`;
  недоступное → `null`. Файл не найден → `200` с `file_size: null` (это не 404).
  Ответ — строка как легла в БД. Коды: `200`, `400` (пустой путь / неизвестный status),
  `422` (нет `path`). Логирует `DEBUG`…`ERROR` (`add_file_by_path`).
- Создать БД руками (необязательно): `python -m app.db.init_db --db catalog.db`.
- **Windows / PowerShell:** оператор `<` там не поддерживается — команда
  `sqlite3 catalog.db < migrations/001_init.sql` не сработает. Вместо неё:
  `Get-Content .\migrations\001_init.sql -Raw | sqlite3 catalog.db` (нужен установленный
  `sqlite3.exe`), либо проще `python -m app.db.init_db --db catalog.db` — он работает
  в любой ОС и не требует sqlite3 CLI.
- Подробности и типовые запросы — [docs_db.md](docs_db.md).

## Что внутри

| Файл | Роль |
|---|---|
| `app/api/routes.py` | оба эндпоинта: валидация → `run_in_threadpool(scan)` → ответ |
| `app/services/scanner.py` | обход на `os.scandir` (быстрее `os.walk`: тип записи из кэша readdir, без лишних `stat`); `scan_directory` — все форматы, `find_files_by_format` — поиск по одному |
| `app/services/paths.py` | `resolve(strict=True)` + проверка `is_relative_to(ALLOWED_ROOTS)` — защита от path traversal |
| `app/core/log_config.py` | JSON-логгер + `ContextVar` с `request_id`. **Не** называется `logging.py` — см. «Частая ошибка» ниже |
| `app/main.py` | middleware: `request_id`, access-log, обработка необработанных исключений |
| `app/db/registry.py` | `insert_record()`, `add_file_by_path()` — записи в реестр |
| `app/db/connection.py` | подключение SQLite (WAL), миграции, зависимость `get_db` для FastAPI |
| `migrations/001_init.sql` | схема таблицы `content_registry` |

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

## Частая ошибка: модуль затмевает stdlib

Если положить файл `logging.py` **в корень проекта** (рядом с точкой входа), приложение падает с:

```
AttributeError: module 'logging' has no attribute 'Filter'
(considering renaming '.../logging.py' since it has the same name
 as the standard library module named 'logging' and prevents importing that standard library module)
```

Причина: `logging`, `json`, `queue`, `types`, `select`, `code`, `copy` — это **top-level модули** stdlib. Python ищет их в `sys.path`, и текущая директория стоит там первой, поэтому локальный `logging.py` выигрывает у стандартного. Внутри него `import logging` возвращает сам себя — у него, естественно, нет `Filter`.

Почему `app/core/logging.py` (изначальный вариант) работал: внутри пакета `import logging` — абсолютный импорт, `app` не является top-level модулем `logging`, поэтому находится stdlib. Ошибка воспроизводится именно когда файл лежит в корне **или** когда запуск идёт из директории, где лежит `logging.py`.

Что делать:

1. Переименовать файл: `logging.py` → `log_config.py` / `app_logging.py` (`logging_setup.py` тоже плох — нет, безопасен, но лучше избегать префиксов путаницы). **Не** пытайтесь «починить» это через `sys.path`-хаки или `importlib` — переименование надёжнее и дешевле.
2. Убедиться, что в корне нет других «затмителей» stdlib.

Проверить проект на такие файлы:

```bash
python tools/check_shadowing.py .
```

Если хочется жёстко запрещать это в CI — добавьте `.pth`-файл нельзя, но можно уронить сборку тем же скриптом (exit code 1).

## Частая ошибка №2: `ModuleNotFoundError: No module named 'app'`

Трейс: `uvicorn.config.load_app` → `import_from_string` → `ModuleNotFoundError: No module named 'app'`.

Ошибка не про uvicorn и не про код приложения — **uvicorn не может импортировать пакет `app`**. Две причины, обе проверяются за 5 секунд:

### 1. Структура плоская, а команда ждёт пакет

Если файлы лежат так:

```
disk_clear/
├── main.py          # ← FastAPI-приложение здесь
├── log_config.py
└── scanner.py
```

то `uvicorn app.main:app` ищет **пакет** `app` с файлом `main.py` внутри. Его нет → ошибка.

**Лечение** (одно из двух):

```powershell
# а) правильная команда для плоской структуры
python -m uvicorn main:app --reload
```

```powershell
# б) привести к структуре пакета
cd disk_clear
New-Item -ItemType Directory app
Move-Item main.py app\main.py
Move-Item log_config.py app\log_config.py
New-Item -ItemType File app\__init__.py
# затем поправить импорты: from app.log_config import ... / from app.scanner import ...
python -m uvicorn app.main:app --reload
```

⚠️ `__init__.py` обязателен: без него это namespace-пакет, и относительные импорты внутри пакета ломаются по-разному в зависимости от способа запуска.

### 2. Запуск из неправильной рабочей директории

`uvicorn app.main:app` ищет `app` в `sys.path`, куда входит **текущая директория**. Если PyCharm запускает с `Working directory` = `C:\`, а проект в `C:\Users\evgeniy.butkov\PycharmProjects\disk_clear`, то `app` не найдётся.

**Лечение в PyCharm:** `Run → Edit Configurations…` → поле **Working directory** → указать корень проекта (`...\disk_clear`), где лежит папка `app`.

**Лечение в коде:** запускайте `run.py` из корня проекта — он не зависит от Working directory, потому что Python добавляет в `sys.path` директорию скрипта:

```bash
python run.py            # работает из любой папки
```

### Почему падал именно дочерний процесс

В трейсе `spawn.py` / `Process SpawnProcess-2`: под Windows uvicorn с `reload=True` стартует импорт приложения в дочернем процессе через `spawn`. Поэтому ошибка импорта появляется в отдельном процессе, а не в том, что вы запустили, — читать трейс сверху вниз бесполезно, смотреть надо на **последнюю строку** (`ModuleNotFoundError`), а не на глубину стека.

### Быстрая диагностика

```powershell
python -c "import app; print(app.__file__)"     # найдётся ли пакет вообще
python -c "import sys; print(sys.path[0])"      # откуда ищется (рабочая директория)
Get-Location                                    # где вы на самом деле
```

Если первая команда падает — дело в структуре/рабочей директории, а не в коде.

## Цвета логирования по уровням

| Уровень | Цвет | ANSI |
|---|---|---|
| `DEBUG` | серый (приглушённый) | `90` |
| `INFO` | зелёный | `32` |
| `WARNING` | жёлтый | `33` |
| `ERROR` | красный | `31` |
| `CRITICAL` | белый на красном + жирный | `1;41;97` |

Посмотреть, как это выглядит:

```bash
python -m tools.demo_colors          # текстовый формат
python -m tools.demo_colors --json   # JSON с подсветкой
```

Цвет применяется по-разному в зависимости от формата:

- **Текстовый** (`LOG_JSON=0`): красится только метка уровня, время приглушено, `request_id` — циан, `extra={...}` — серым. Удобно читать глазами.
- **JSON** (`LOG_JSON=1`): цвет оборачивает **всю строку целиком**, а не значение поля `"level"`. Это принципиально: если покрасить значение внутри JSON, строка перестанет парситься. `JsonFormatter(color=True)` остаётся валидным JSON после снятия ANSI.

Почему цвета не «всегда включены» — `color="auto"` по умолчанию:

- в пайпе (`uvicorn ... | jq`) и при записи в файл цвета **автоматически выключаются**, иначе `jq`/`grep` ломаются на escape-последовательностях;
- `NO_COLOR=1` — стандарт [no-color.org](https://no-color.org), уважается всегда; `FORCE_COLOR=1` — наоборот, включает принудительно (важно для `| less -R`);
- `TERM=dumb` → без цветов;
- Windows: современные терминалы (Windows Terminal, PyCharm, VSCode) понимают ANSI из коробки; в старом `conhost` вы увидите `←[32m`, поэтому там цвета просто не включатся (`isatty` есть, но VT выключен — если такое случится, поставьте `LOG_COLOR=never`).

Задать жёстко: `LOG_COLOR=always` (или `never`) в `.env` / Run Configuration.

### Бонус: не спамим при закрытом пайпе

`SafeStreamHandler` глушит `BrokenPipeError`. Без него `uvicorn app.main:app | head -20` печатает десятки блоков `--- Logging error ---` с трейсбеками — знакомая картина при отладке через `head`/`grep -m1`.
