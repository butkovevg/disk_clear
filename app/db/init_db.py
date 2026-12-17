"""CLI: создать/обновить схему БД.

    python -m app.db.init_db --db catalog.db
    python -m app.db.init_db --db catalog.db --check   # только показать версию
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.core.log_config import setup_logging
from app.db.connection import SCHEMA_VERSION, apply_migrations, connect


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Инициализация схемы каталога контента")
    parser.add_argument("--db", required=True, help="путь к файлу БД, например catalog.db")
    parser.add_argument("--migrations", default=None, help="папка с .sql-миграциями")
    parser.add_argument("--check", action="store_true", help="только показать версию схемы")
    args = parser.parse_args(argv)

    setup_logging("INFO", json_logs=False, color="auto")

    db_path = Path(args.db)
    if args.check:
        if not db_path.exists():
            print(f"БД не найдена: {db_path}")
            return 1
        conn = connect(db_path)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        print(f"{db_path}: schema_version={version} (ожидается {SCHEMA_VERSION}), таблиц={tables}")
        return 0 if version == SCHEMA_VERSION else 2

    conn = connect(db_path)
    version = apply_migrations(conn, Path(args.migrations) if args.migrations else None)
    tables = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    print(f"Готово: {db_path}")
    print(f"  schema_version = {version}")
    print(f"  таблицы: {', '.join(tables)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
