"""
Pictures for the documentation, taken from the running program with the throwaway test database of tests/integration_live.py.
Nothing is painted in: only containers of the test are listed, so that no private names are published.

    python scripts/make-screenshots.py       (after: integration_live.py create, attach, run)
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("TUFU_IT_DIR") or ROOT / ".integration")
sys.path.insert(0, str(ROOT))
os.environ.update(TUFU_DATA_DIR=str(WORK / "pictures"), TUFU_MEMORY_CREDENTIALS="1", QT_QPA_PLATFORM="offscreen", QT_QPA_FONTDIR="C:/Windows/Fonts")
(WORK / "pictures").mkdir(parents=True, exist_ok=True)

from PySide6.QtWidgets import QApplication

from app.core.context import AppContext
from app.ui.main_window import MainWindow
from app.ui.widgets import Toast

TEST = "tufu-it-oracle"
SHOTS = [("dashboard", "glass", "dark", "dashboard-glass"), ("dashboard", "solid", "dark", "dashboard"), ("dashboard", "classic", "light", "dashboard-classic"),
         ("create", "solid", "dark", "create-container"), ("sql", "glass", "light", "sql-glass-light"), ("appearance", "glass", "dark", "appearance")]
SQL = "-- One session for each tab. Nothing is saved before Commit\nSELECT id, name\nFROM   it_src.t\nWHERE  id <= 50\nORDER BY id;"


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctx = AppContext(legacy_config=WORK / "none.json")
    everything = ctx.docker.containers
    ctx.docker.containers = lambda: [c for c in everything() if c["name"] == TEST]
    ctx.register_profile("Test database", {**json.loads((WORK / "state.json").read_text(encoding="utf-8")), "environment": "Testing", "windows_dump_path": "", "container_dump_path": ""})
    ctx.config.set_active_profile_name("Test database")
    win = MainWindow(ctx)
    win.resize(1360, 850)
    win.show()

    def spin(seconds, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            app.processEvents()
            time.sleep(0.01)
    out = ROOT / "docs" / "images"
    for page, style, mode, name in SHOTS:
        win.set_look(style=style, color_mode=mode)
        win.go(page)
        spin(8 if page in ("dashboard", "create") else 1)
        if page == "sql":
            tab = win.pages["sql"].tab()
            tab.editor.setPlainText(SQL)
            tab._execute([SQL.split("\n", 1)[1].rstrip(";")])
            spin(20, lambda: not tab.busy)
            spin(0.5)
        for t in list(Toast._open):
            t.hide()
        spin(0.3)
        win.grab().save(str(out / f"{name}.png"))
        print(name, flush=True)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
