"""Where the application keeps its files. Never inside the PyInstaller extraction folder."""

import os
from pathlib import Path

from app import system


def data_dir() -> Path:
    """Per-user data folder. TUFU_DATA_DIR overrides it (tests, portable use)."""
    override = os.environ.get("TUFU_DATA_DIR")
    root = Path(override) if override else system.current.data_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def config_file() -> Path:
    return data_dir() / "config.json"


def database_file() -> Path:
    return data_dir() / "tufu.db"


def log_dir() -> Path:
    return data_dir() / "logs"
