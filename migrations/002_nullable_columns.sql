-- ============================================================================
--  002. media_type и file_size становятся NULLABLE
--
--  Причина: метод add_file_by_path() заполняет строку ПО ВОЗМОЖНОСТИ:
--    * файл не найден / не читается   -> file_size = None (и sha256 = None)
--    * расширение неизвестно          -> media_type = None
--  Строгие NOT NULL из ТЗ не давали сохранить такую строку.
--
--  SQLite не поддерживает DROP NOT NULL, поэтому таблица пересоздаётся:
--  копируем данные в новую, старую удаляем, новую переименовываем.
--  Остальные колонки и CHECK-ограничения не меняются.
--  (NULL проходит CHECK: нарушением считается только FALSE, а не NULL.)
-- ============================================================================

PRAGMA user_version = 2;

BEGIN TRANSACTION;

CREATE TABLE content_registry_v2 (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    volume_id       INTEGER NOT NULL,
    relative_path   TEXT    NOT NULL,
    filename        TEXT    NOT NULL,
    extension       TEXT    NOT NULL,
    media_type      TEXT
                    CHECK (media_type IN ('PHOTO', 'VIDEO', 'RAW')),
    file_size       INTEGER
                    CHECK (file_size >= 0),
    sha256          TEXT,
    pixel_sha256    TEXT,
    phash           INTEGER,
    dhash           INTEGER,
    status          TEXT    NOT NULL DEFAULT 'UNPROCESSED'
                    CHECK (status IN ('UNPROCESSED', 'ARCHIVED', 'BLACKLISTED',
                                      'QUARANTINE', 'DUPLICATE_SIMILAR', 'DOCUMENTS')),
    notes           TEXT,
    comment         TEXT,
    mt              TEXT
);

INSERT INTO content_registry_v2 (
    id, volume_id, relative_path, filename, extension,
    media_type, file_size,
    sha256, pixel_sha256, phash, dhash,
    status, notes, comment, mt
)
SELECT
    id, volume_id, relative_path, filename, extension,
    media_type, file_size,
    sha256, pixel_sha256, phash, dhash,
    status, notes, comment, mt
FROM content_registry;

DROP TABLE content_registry;

ALTER TABLE content_registry_v2 RENAME TO content_registry;

COMMIT;
