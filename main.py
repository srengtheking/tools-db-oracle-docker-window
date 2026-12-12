"""
Main entry point for Oracle Docker DB Tool.
Sets up Windows DPI awareness, application metadata, icon, and launches the Tkinter GUI.
"""

import os
import sys
import ctypes
import traceback
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.gui import OracleDBToolGUI
from app.logger import logger
from app.utils import get_resource_dir


def set_windows_dpi_awareness():
    """Enable high-DPI awareness on Windows 10/11 to avoid blurry fonts."""
    if os.name == "nt":
        try:
            # Per-monitor DPI awareness v2 (Windows 10 1703+)
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                # System DPI awareness fallback
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

        try:
            # Set Windows AppUserModelID for proper taskbar icon grouping
            app_id = "tufu.dbtools.oracle.v1"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def main():
    """Initialize and run application."""
    set_windows_dpi_awareness()

    root = tk.Tk()

    # Load application icon if present
    icon_path = get_resource_dir() / "assets" / "image" / "TUFU-DB-Tools-app.ico"
    if not icon_path.exists():
        icon_path = get_resource_dir() / "assets" / "icon.ico"
    if icon_path.exists():
        try:
            # default= applies the icon to every dialog window too
            root.iconbitmap(default=str(icon_path))
        except Exception:
            pass

    # Global unhandled exception handler
    def _handle_exception(exc_type, exc_value, exc_traceback):
        err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        logger.error(f"Unhandled exception:\n{err_msg}")
        messagebox.showerror(
            "Application Error",
            f"An unexpected error occurred:\n\n{exc_value}\n\nPlease check the logs for details."
        )

    sys.excepthook = _handle_exception

    try:
        app = OracleDBToolGUI(root)
        root.mainloop()
    except Exception as e:
        logger.error(f"Fatal error in mainloop: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
