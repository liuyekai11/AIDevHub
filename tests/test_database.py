"""The legacy database test, now using an isolated temporary database.

It used to call ``init_db()`` against the real ``data/ai_dev_hub.db``; no
automated test may modify the user's database.
"""
from sqlalchemy import inspect

from app.database import database as db


def test_init_db_creates_tables_in_isolated_database(tmp_path):
    engine = db.create_engine_for(tmp_path / "isolated.db")
    try:
        init_engine = db.get_engine()
        assert engine is not init_engine
        db.init_db(engine)
        assert "projects" in inspect(engine).get_table_names()
        # The production database file is not involved at all.
        assert engine.url.database.endswith("isolated.db")
    finally:
        engine.dispose()
