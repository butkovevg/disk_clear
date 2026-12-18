# База данных: реестр контента (SQLite)

## Файлы

| Файл | Роль |
|---|---|
| `migrations/001_init.sql` | схема: таблица `content_registry`, CHECK на enum, `PRAGMA user_version = 1` |
| `app/db/connection.py` | `connect`, `apply_migrations`, `init_db`, `get_db` (зависимость FastAPI), `normalize_enum`, `normalize_extension` |
| `app/db/registry.py` | `insert_record()` — одна запись в таблицу за вызов |
| `app/db/hashing.py` | `to_db_signed` / `from_db_signed` / `hamming_distance` для 64-битных хэшей |
| `app/db/init_db.py` | CLI: `python -m app.db.init_db --db catalog.db [--check]` |
| `tests/test_schema.py` | 24 теста: колонки, CHECK, NOT NULL, автоинкремент, вставка |
| `tests/test_hashing.py` | 10 тестов: round-trip, OverflowError/REAL, Хэмминг |
| `tests/test_registry_api.py` | 6 тестов эндпоинта `/api/v1/registry/ids` |
| `migrations/002_nullable_columns.sql` | `media_type` и `file_size` допускают NULL (пересоздание таблицы — SQLite не умеет DROP NOT NULL) |
| `tests/test_add_file.py` | 16 тестов `add_file_by_path`: существующий/отсутствующий файл, классификация, уровни логов |

## Создание БД

```bash
# вариант 1 — из Python (создаст папку, включит WAL)
python -m app.db.init_db --db catalog.db

# вариант 2 — чистый SQL (bash / Linux / macOS)
sqlite3 catalog.db < migrations/001_init.sql

# вариант 2 для Windows PowerShell: '<' там не поддерживается
Get-Content .\migrations\001_init.sql -Raw | sqlite3 catalog.db   # нужен sqlite3.exe в PATH
```

**Если `python -m app.db.init_db` отвечает `No module named app.db.init_db`** —
в рабочей папке неполная копия кода (есть `app/db`, но нет `init_db.py`).
Проверка: `Get-ChildItem app\db` (Windows) / `ls app/db` (bash) — внутри должны быть
`__init__.py`, `connection.py`, `registry.py`, `hashing.py`, `init_db.py`.

Это необязательно: эндпоинт сам применяет миграции при первом обращении
(путь задаётся `DB_PATH`, по умолчанию `catalog.db` в текущей папке).

## Схема

Одна строка = один **физический файл**: где лежит + что это за контент + статус решения.

| Колонка | Тип | Смысл |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | растёт с каждой записью |
| `volume_id` | INTEGER NOT NULL | на каком диске лежит |
| `relative_path` | TEXT NOT NULL | путь от корня диска (включая папки) |
| `filename` | TEXT NOT NULL | имя файла |
| `extension` | TEXT NOT NULL | расширение, нижний регистр без точки |
| `media_type` | TEXT, NULL разрешён (002) | `PHOTO` / `VIDEO` / `RAW` (CHECK); NULL = расширение неизвестно |
| `file_size` | INTEGER, NULL разрешён (002) | размер в байтах; NULL = файл не найден/не читается |
| `sha256` | TEXT | точный хэш файла (может быть NULL — ещё не посчитан) |
| `pixel_sha256` | TEXT | хэш пикселей без метаданных |
| `phash` | INTEGER | 64-бит перцептивный хэш |
| `dhash` | INTEGER | 64-бит разностный хэш |
| `status` | TEXT NOT NULL DEFAULT `'UNPROCESSED'` | `UNPROCESSED` / `ARCHIVED` / `BLACKLISTED` / `QUARANTINE` / `DUPLICATE_SIMILAR` / `DOCUMENTS` (CHECK) |
| `notes` / `comment` / `mt` | TEXT | свободные поля по ТЗ |

Что решено на уровне схемы:

- **CHECK на enum.** `'archived'` и `'ARCHIVED'` — одна и та же запись, а не две:
  без CHECK `WHERE status='ARCHIVED'` молча вернёт пусто, и данные «пропадут».
  `insert_record()` дополнительно нормализует к верхнему регистру — ошибка ловится
  до базы, с понятным сообщением (`ValueError` вместо `IntegrityError`).
- **`sha256` не UNIQUE — осознанно.** Строка описывает файл, а не контент:
  два снимка на разных дисках с одним содержимым живут двумя строками с одним хэшем.
  Дедупликация — это `WHERE sha256 = ? GROUP BY sha256`, отдельным запросом.
- **Миграция 002: `media_type` и `file_size` стали NULLABLE.** Метод
  `add_file_by_path()` обязан уметь сохранить строку с None там, где параметр
  получить не удалось. SQLite не умеет `DROP NOT NULL`, поэтому 002 пересоздаёт
  таблицу (копирование данных + rename). Остальные NOT NULL не тронуты.
- **Версия схемы** в `PRAGMA user_version` — сейчас **2** (`001` + `002`).
  Следующая миграция — `003_*.sql`, `apply_migrations()` применит её сам,
  повторный запуск идемпотентен.

## Вставка записи

```python
from app.db.connection import init_db
from app.db.registry import insert_record

conn = init_db("catalog.db")
id_ = insert_record(
    conn,
    volume_id=1,
    relative_path="DCIM/100PHOTO",
    filename="IMG_0001.JPG",
    extension=".JPG",          # -> "jpg"
    media_type="photo",        # -> "PHOTO"
    file_size=2_097_152,
    sha256="a" * 64,
    phash=0xDEADBEEFCAFEBABE,  # -> signed INTEGER, биты сохраняются
    status="archived",         # -> "ARCHIVED"
)
```

Один вызов — одна строка, возвращается `id`.

## Добавление файла по пути: `add_file_by_path()`

```python
from app.db.connection import init_db
from app.db.registry import add_file_by_path

conn = init_db("catalog.db")
row = add_file_by_path(conn, r"C:\DCIM\100PHOTO\IMG_0001.JPG", volume_id=1)
print(row)   # строка КАК ОНА ЛЕГЛА В БД: полный SELECT по id
```

| Параметр | По умолчанию | Смысл |
|---|---|---|
| `conn` | — | соединение из `init_db()` / `connect()` |
| `file_path` | — | полный путь к файлу |
| `volume_id` | `1` | справочника дисков пока нет — диск задаётся вызывающим |
| `status` | `UNPROCESSED` | статус решения |
| `notes`, `comment` | `None` | свободные поля |
| `with_sha256` | `True` | считать ли точный хэш (чтение файла кусками) |

Что заполняется из файла, а что остаётся `None`:

| Поле | Источник | Если не удалось |
|---|---|---|
| `filename`, `relative_path`, `extension` | сам путь | `extension=""` если расширения нет |
| `media_type` | расширение: RAW-набор → `RAW`, `images` → `PHOTO`, `video` → `VIDEO` | `None` (неизвестное расширение) |
| `file_size` | `stat()` | `None` — файл не найден/не читается |
| `sha256` | чтение файла | `None` — нет файла/доступа, или `with_sha256=False` |
| `pixel_sha256`, `phash`, `dhash` | — | всегда `None`: требуют декодирования изображения (PIL не подключён) |
| `mt` | — | всегда `None`: семантика поля в ТЗ не раскрыта |

**Уровни логирования** (`app.db.registry`, цвета по уровням из `log_config`):

| Уровень | Когда |
|---|---|
| `DEBUG` | разбор пути, классификация расширения, размер, причины каждого `None` |
| `INFO` | строка успешно добавлена: `id`, путь, размер, медиатип, статус |
| `WARNING` | файл не найден/не файл, `stat` или чтение не удалось → `file_size`/`sha256` = None |
| `ERROR` | путь не указывает на файл (`ValueError`) или БД отклонила запись |

## Эндпоинты

### GET /api/v1/registry/ids

```
GET /api/v1/registry/ids
```

SQL (`REGISTRY_IDS_SQL` в `app/api/routes.py`):

```sql
SELECT id FROM content_registry WHERE id BETWEEN 1 AND 11 ORDER BY id
```

```json
{ "ids": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "count": 11 }
```

- Пустая таблица → `{"ids": [], "count": 0}`.
- Записей больше 11 → всё равно `1..11`: диапазон задан в самом запросе.
- Записей меньше 11 → возвращаются те, что есть.

### POST /api/v1/registry/files — добавление записи

Тело (только `path` обязателен):

```json
{
  "path": "C:\\DCIM\\100PHOTO\\IMG_0001.JPG",
  "volume_id": 1,
  "status": "UNPROCESSED",
  "notes": "со старого диска",
  "comment": "сверено вручную",
  "with_sha256": true
}
```

**Заполнение атрибутов строки:**

| Атрибут | Откуда берётся |
|---|---|
| `path` → `filename`, `relative_path`, `extension` | из запроса, из самого пути |
| `media_type` | из расширения файла: RAW-набор → `RAW`, `images` → `PHOTO`, `video` → `VIDEO`; иначе `null` |
| `file_size`, `sha256` | `stat()` и чтение файла; файл не найден/не читается → `null` |
| `volume_id`, `status`, `notes`, `comment` | из запроса (status нормализуется: `archived` → `ARCHIVED`) |
| `pixel_sha256`, `phash`, `dhash`, `mt` | всегда `null` (декодирование не подключено / семантика `mt` неизвестна) |
| `id` | AUTOINCREMENT, присваивается при вставке |

Ответ — полная строка как она легла в БД (все 15 колонок).

| Код | Когда |
|---|---|
| `200` | строка создана (в т.ч. файл не найден — `file_size: null`, это не 404) |
| `400` | путь не указывает на файл, неизвестный `status`, `volume_id: null` |
| `422` | в теле нет `path` |

## Хэши: почему нужен to_db_signed

`phash`/`dhash` — 64 бита **без знака**, а SQLite хранит INTEGER как **signed** 64-bit.
Что происходит с `0xFFFFFFFFFFFFFFFF` (2^64−1):

| Как пишем | Результат |
|---|---|
| Python-драйвер `execute("...", (big,))` | `OverflowError` — не записывается |
| чистый SQL `INSERT ... (18446744073709551615)` | `typeof = real`, значение округляется — **младшие биты потеряны** |

Второй случай опаснее: ошибки нет, а расстояния Хэмминга врут — дубли перестают
находиться. `to_db_signed()` / `from_db_signed()` хранят те же 64 бита как signed
(биты не меняются, round-trip проверен тестами на 1000 случайных значений).

## Типовые запросы

```sql
-- все копии одного файла (по точному хэшу)
SELECT volume_id, relative_path, filename, status
  FROM content_registry WHERE sha256 = ?;

-- сколько уникального контента и сколько физических копий
SELECT count(DISTINCT sha256) AS unique_content, count(*) AS physical_files
  FROM content_registry WHERE sha256 IS NOT NULL;

-- что ещё не разобрано
SELECT id, filename, file_size FROM content_registry
 WHERE status = 'UNPROCESSED' ORDER BY id;

-- дубликаты по хэшу: контент, у которого больше одной копии
SELECT sha256, count(*) AS copies
  FROM content_registry WHERE sha256 IS NOT NULL
 GROUP BY sha256 HAVING count(*) > 1;

-- битые файлы
SELECT id, relative_path, filename FROM content_registry
 WHERE media_type = 'RAW' AND status = 'QUARANTINE';
```

## Известные ограничения

- **Нет индексов** (в ТЗ их не было). Типовые запросы по `sha256`/`status` на
  десятках тысяч строк начнут сканировать таблицу — индексы добавляются одной
  миграцией `002_*.sql`, если понадобятся.
- **`volume_id` — свободное число**, ссылки на справочник дисков в схеме нет:
  существование диска приложение проверяет само (или позже добавит таблицу `volumes`).
- **`relative_path` без нормализации регистра.** На Windows `C:\\Photos` и
  `c:\\photos` — одна папка, а в базе это разные строки.
- **`mt`** — поле из ТЗ без описанной семантики, хранится как есть.
- `PRAGMA foreign_keys` — соединение-локальная настройка: открывайте БД через
  `app.db.connection.connect()`, а не «сырым» `sqlite3.connect()`.
- `*.db` в `.gitignore` — файл базы в git не попадает.
