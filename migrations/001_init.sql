-- ============================================================================
--  Реестр контента — схема SQLite
--
--  Применение:
--      sqlite3 catalog.db < migrations/001_init.sql
--  или (создаст папку, включит WAL и foreign_keys):
--      python -m app.db.init_db --db catalog.db
--
--  Один файл = одна запись о ФИЗИЧЕСКОМ файле: где лежит (volume_id, путь)
--  + что это за контент (хэши, тип, размер) + статус решения.
--  Поэтому sha256 здесь НЕ уникален: две копии одного фото на разных дисках —
--  две строки с одним хэшем (в исходном ТЗ UNIQUE у sha256 не был указан).
-- ============================================================================

PRAGMA foreign_keys = ON;

-- Версия схемы для миграций: следующий файл 002_*.sql применится сам
PRAGMA user_version = 1;

BEGIN TRANSACTION;

CREATE TABLE IF NOT EXISTS content_registry (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,

    -- Где лежит файл
    volume_id       INTEGER NOT NULL,              -- На каком диске лежит
    relative_path   TEXT    NOT NULL,              -- Путь от корня диска (включая папки)
    filename        TEXT    NOT NULL,
    extension       TEXT    NOT NULL,

    -- Что это за файл
    media_type      TEXT    NOT NULL
                    CHECK (media_type IN ('PHOTO', 'VIDEO', 'RAW')),
    file_size       INTEGER NOT NULL,

    -- Хэши
    sha256          TEXT,                          -- Точный хэш файла
    pixel_sha256    TEXT,                          -- Хэш пикселей без метаданных
    phash           INTEGER,                       -- 64-bit перцептивный хэш (фото / главный кадр видео)
    dhash           INTEGER,                       -- 64-bit разностный хэш

    -- Статус и решение пользователя
    status          TEXT    NOT NULL DEFAULT 'UNPROCESSED'
                    CHECK (status IN ('UNPROCESSED', 'ARCHIVED', 'BLACKLISTED',
                                      'QUARANTINE', 'DUPLICATE_SIMILAR', 'DOCUMENTS')),
    notes           TEXT,
    comment         TEXT,
    mt              TEXT
);

COMMIT;
