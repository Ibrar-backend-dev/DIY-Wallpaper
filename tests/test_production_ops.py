import sqlite3

import pytest

from app.db import CACHE_STATE_KEY, AppConfig, CacheState, SessionLocal, init_db
from scripts.backup_database import backup_database


def test_feed_cache_version_is_shared_in_the_database():
    init_db()
    with SessionLocal() as session:
        before = session.get(CacheState, CACHE_STATE_KEY).version
        session.add(AppConfig(key="cache_version_test", value="changed", value_type="string"))
        session.commit()

    with SessionLocal() as session:
        after = session.get(CacheState, CACHE_STATE_KEY).version

    assert after > before


def test_sqlite_backup_contains_committed_data(tmp_path):
    source = tmp_path / "source.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample VALUES ('preserved')")

    result = backup_database(backup, f"sqlite:///{source.as_posix()}")

    assert result == backup.resolve()
    with sqlite3.connect(result) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == ("preserved",)


def test_backup_refuses_to_overwrite_source(tmp_path):
    source = tmp_path / "source.sqlite3"
    source.touch()

    with pytest.raises(ValueError, match="must not overwrite"):
        backup_database(source, f"sqlite:///{source.as_posix()}")
