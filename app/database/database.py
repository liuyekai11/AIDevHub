"""SQLAlchemy database setup for AI Dev Hub."""
from __future__ import annotations

from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from .models import Base
from ..core.config import get_settings


settings = get_settings()
DATABASE_URL = f"sqlite:///{settings.database_path}"

engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_engine():
    return engine


def get_session():
    return SessionLocal()


def init_db():
    Base.metadata.create_all(bind=engine)
