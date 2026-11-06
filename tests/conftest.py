"""Shared test fixtures.

Database tests never touch the production database (``data/ai_dev_hub.db``):
each test gets its own temporary SQLite file, its own engine and its own
session factory, all of which are disposed/closed when the test ends.
"""
from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker

from app.database import database as db


@pytest.fixture()
def db_path(tmp_path):
    """Path of a temporary SQLite file for one test."""
    return tmp_path / "test_ai_dev_hub.db"


@pytest.fixture()
def db_engine(db_path):
    """Isolated engine with the P1.4-A schema and foreign keys enabled."""
    engine = db.create_engine_for(db_path)
    db.init_db(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def session_factory(db_engine):
    return sessionmaker(bind=db_engine, autoflush=False, autocommit=False,
                        future=True)


@pytest.fixture()
def session(session_factory):
    session = session_factory()
    try:
        yield session
        session.commit()
    finally:
        session.close()


@pytest.fixture()
def project_service(session_factory):
    from app.projects.service import ProjectService

    return ProjectService(session_factory=session_factory)


@pytest.fixture()
def context_service(session_factory):
    from app.projects.service import ProjectContextService

    return ProjectContextService(session_factory=session_factory)


@pytest.fixture()
def project_dir(tmp_path):
    """Existing directory usable as a project root."""
    path = tmp_path / "project"
    path.mkdir()
    return path
