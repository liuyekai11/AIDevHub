"""ORM models for AI Dev Hub (basic placeholders)."""
from __future__ import annotations

from sqlalchemy.orm import declarative_base
from sqlalchemy import Column, Integer, String, Boolean, Text

Base = declarative_base()


class SystemConfig(Base):
    __tablename__ = "system_config"
    id = Column(Integer, primary_key=True)
    key = Column(String(128), unique=True, nullable=False)
    value = Column(Text, nullable=True)


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    name = Column(String(256), nullable=False)
    path = Column(String(1024), nullable=False)
    enabled = Column(Boolean, default=True)
