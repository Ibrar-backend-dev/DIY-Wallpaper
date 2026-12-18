"""Create a consistent SQLite database backup."""
import argparse
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import DATABASE_URL  # noqa: E402


def backup_database(output: Path | None = None, database_url: str | None = None) -> Path:
    url = make_url(database_url or DATABASE_URL)
    if url.get_backend_name() != "sqlite":
        raise ValueError(
            "This command backs up SQLite only. For PostgreSQL, configure automated "
            "provider backups or use pg_dump with credentials supplied through a protected "
            "password file."
        )
    if not url.database or url.database == ":memory:":
        raise ValueError("A file-backed SQLite database is required for backups.")

    if output is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = ROOT / "backups" / f"wallstudio-{stamp}.sqlite3"
    output = output.resolve()
    source_path = Path(url.database).resolve()
    if output == source_path:
        raise ValueError("Backup output must not overwrite the source database.")
    if output.exists():
        raise FileExistsError(f"Backup already exists: {output}")

    output.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url)
    try:
        with engine.connect() as source, closing(sqlite3.connect(output)) as target:
            source.connection.driver_connection.backup(target)
    finally:
        engine.dispose()
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Backup filename (default: backups/ with UTC timestamp)")
    args = parser.parse_args()
    path = backup_database(args.output)
    print(f"SQLite backup created: {path}")
