"""Configuration management for AI Dev Hub."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "logs"


class Settings:
    """Lightweight settings container that reads from environment.

    We avoid depending on pydantic.BaseSettings to maintain compatibility
    with different pydantic versions in the environment.
    """

    def __init__(self):
        # ensure directories exist
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        LOGS_DIR.mkdir(parents=True, exist_ok=True)

        # load .env if present
        load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)

        self.app_name: str = os.getenv("APP_NAME", "AI Dev Hub")
        self.environment: str = os.getenv("ENVIRONMENT", "development")
        self.database_path: Path = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "ai_dev_hub.db")))
        self.logs_path: Path = Path(os.getenv("LOGS_PATH", str(LOGS_DIR / "ai_dev_hub.log")))
        self.deepseek_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        self.default_model: str = os.getenv("DEFAULT_MODEL", "deepseek-flash")


def get_settings() -> Settings:
    return Settings()
