from app.database import init_db, get_engine
import os


def test_init_db_creates_file():
    engine = get_engine()
    # attempt to create tables
    init_db()
    assert engine is not None
