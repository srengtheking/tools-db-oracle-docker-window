"""
Logging module for Oracle Docker DB Tool.
Provides thread-safe in-memory, file, and GUI-synchronized logging with automatic password masking.
"""

import os
import threading
import datetime
from pathlib import Path
from typing import Callable, List, Optional
from collections import deque
from app.core.paths import log_dir
from app.utils import mask_password


class Logger:
    """
    Thread-safe Logger that broadcasts masked log messages to listeners (GUI)
    and persists them to log files.
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(Logger, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._listeners: List[Callable[[str, str], None]] = []
        self._history: deque = deque(maxlen=10000)  # (timestamp_str, level, message)
        self._history_lock = threading.Lock()
        self._log_dir = log_dir()
        self._current_password: Optional[str] = None
        self._secrets: set = set()

        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def set_active_password(self, password: Optional[str]):
        """Set the active password to ensure it is always masked in logs."""
        self._current_password = password
        self.register_secret(password)

    def register_secret(self, secret: Optional[str]):
        """Mask this value in every log line from now on."""
        if secret and len(secret) >= 3:
            self._secrets.add(secret)

    def scrub(self, text: str) -> str:
        """Remove every known password from the text."""
        text = mask_password(str(text), self._current_password)
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = mask_password(text, secret)
        return text

    def subscribe(self, callback: Callable[[str, str], None]):
        """Register a callback (message: str, level: str) -> None for GUI updates."""
        with self._history_lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[str, str], None]):
        """Unregister a GUI callback."""
        with self._history_lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def log(self, message: str, level: str = "INFO"):
        """
        Log a message with the specified level.
        Levels: INFO, SUCCESS, WARNING, ERROR, DEBUG
        """
        now = datetime.datetime.now()
        timestamp = now.strftime("%H:%M:%S")
        date_str = now.strftime("%Y-%m-%d")

        # Mask passwords
        sanitized_msg = self.scrub(message)
        formatted_entry = f"[{timestamp}] [{level.upper()}] {sanitized_msg}"

        with self._history_lock:
            self._history.append((timestamp, level.upper(), sanitized_msg))
            listeners = list(self._listeners)

        # Notify GUI listeners
        for listener in listeners:
            try:
                listener(formatted_entry, level.upper())
            except Exception:
                pass

        # Write to log file
        self._write_to_file(date_str, formatted_entry)

    def info(self, message: str):
        self.log(message, "INFO")

    def success(self, message: str):
        self.log(message, "SUCCESS")

    def warning(self, message: str):
        self.log(message, "WARNING")

    def error(self, message: str):
        self.log(message, "ERROR")

    def debug(self, message: str):
        # Every Docker call: useful when troubleshooting, noise otherwise
        if os.environ.get("TUFU_DEBUG"):
            self.log(message, "DEBUG")

    def _write_to_file(self, date_str: str, formatted_entry: str):
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            log_file = self._log_dir / f"app_{date_str}.log"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(formatted_entry + "\n")
        except Exception:
            pass

    def get_history(self) -> List[tuple[str, str, str]]:
        """Get copy of all logged items."""
        with self._history_lock:
            return list(self._history)

    def get_full_text(self) -> str:
        """Get full log as a single string."""
        with self._history_lock:
            return "\n".join(
                f"[{t}] [{lvl}] {msg}" for t, lvl, msg in self._history
            )

    def clear(self):
        """Clear in-memory log history."""
        with self._history_lock:
            self._history.clear()

    def get_log_dir(self) -> Path:
        return self._log_dir

    def save_to_custom_file(self, target_path: Path) -> bool:
        """Save current full log buffer to a designated file."""
        try:
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(self.get_full_text())
            return True
        except Exception as e:
            self.error(f"Failed to save log to {target_path}: {e}")
            return False


# Global singleton logger instance
logger = Logger()
