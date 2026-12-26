"""Where the application keeps its files. Never inside the PyInstaller extraction folder."""

import os
from pathlib import Path


def data_dir() -> Path:
    """Per-user data folder. TUFU_DATA_DIR overrides it (tests, portable use)."""
    override = os.environ.get("TUFU_DATA_DIR")
    if override:
        root = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        root = Path(base) / "TUFU-DEV" / "TUFU DB Tools"
    root.mkdir(parents=True, exist_ok=True)
    return root


def config_file() -> Path:
    return data_dir() / "config.json"


def database_file() -> Path:
    return data_dir() / "tufu.db"


def log_dir() -> Path:
    return data_dir() / "logs"
