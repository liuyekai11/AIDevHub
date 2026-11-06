"""Shared test fixtures.

Database tests never touch the production database (``data/ai_dev_hub.db``):
each test gets its own temporary SQLite file, its own engine and its own
session factory, all of which are disposed/closed when the test ends.
"""
from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker

from app.database import database as db


@pytest.fixture(autouse=True)
def _isolate_tmp_from_enclosing_repository(tmp_path):
    """Give every test's ``tmp_path`` a ``.git`` marker.

    Pytest creates its temp trees under the user's temp directory, which can
    sit inside some unrelated repository's working tree (an accidental
    ``git init`` in the home directory is the classic case). Git then
    resolves every temp directory to that repository, and behaviour depends
    on the developer's machine. An empty ``.git`` directory is not a valid
    repository, but it stops Git from searching above ``tmp_path``; tests
    that need a real repository create one explicitly.
    """
    marker = tmp_path / ".git"
    if not marker.exists():
        try:
            marker.mkdir()
        except OSError:
            pass
    yield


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
