"""
Pictures for the user guide and the website: python scripts/make-guide-images.py [folder] [page,page...] [look as JSON] [en|km]

Everything in them is sample data. Settings, passwords and Docker are replaced (tests/helpers.py), so no real
connection, file name or server can appear in a picture.
"""

import datetime
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
import helpers  # noqa: E402  first: isolates settings and credentials

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core.context import AppContext  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.widgets import Toast  # noqa: E402

GB = 1024 ** 3
# start is only for reports; the guide does not use it
FILES = {"dashboard": "dashboard", "create": "create", "containers": "containers", "connections": "connections", "sql": "sql", "backup": "backup",
         "restore": "restore", "scheduler": "schedules", "charset": "charset", "appearance": "appearance", "guide": "guide", "start": "start"}
DUMPS = [{"name": f"{n}.DMP{z}", "size": int(s * GB), "modified": m, "path": "", "kind": "Dump"} for n, z, s, m in (
    ("SCHED_1A2B3C4D_20261227_220004", ".gz", .41, "2026-12-27 22:06"), ("SCHED_1A2B3C4D_20261226_220003", ".gz", .40, "2026-12-26 22:06"), ("HR_20261220_101500", "", 1.2, "2026-12-20 10:21"))]


def context():
    c = AppContext(legacy_config=Path("none"))
    d = c.docker = helpers.FakeDocker()
    d.images = lambda: [{"ref": r, "repository": r.split(":")[0], "tag": "tufu", "id": "a1b2c3", "size": "8.85GB", "size_bytes": 9 * GB, "created": "2026-12-01", "oracle": v, "used_by": u}
                        for r, v, u in (("hunsreng/oracle12c:tufu", "12c", "oracle12c"), ("princetufu/oracle19c:tufu", "19c", ""))]
    d.networks = lambda: []
    d.run_docker_command = lambda a, *k, **q: (0, "DIR=/opt/oracle/oradata\nVAR=ORACLE_SID\nVAR=ORACLE_PDB\nVAR=ORACLE_PWD\nVAR=ORACLE_CHARACTERSET", "")
    d.inspect = lambda *a: {"Architecture": "amd64", "Config": {"Env": ["ORACLE_HOME=/opt/oracle/product/12.2.0.1/dbhome_1", "RUN_FILE=runOracle.sh"]}}
    folder = "C:\\OracleData\\sample\\dpdump"
    for name, extra in (("Oracle 12c Local", {"container": "oracle12c", "port": 1535, "environment": "Development", "windows_dump_path": folder, "container_dump_path": "/opt/oracle/dpdump"}),
                        ("Test server", {"host": "db.example.com", "container": "", "port": 1521, "environment": "Testing"})):
        c.config.save_profile(name, {"service": "ORCLPDB1", "username": "system", "password": "", "host": "localhost", "oracle_version": "12c", **extra})
    c.config.data["profiles"] = {k: v for k, v in c.config.data["profiles"].items() if k in ("Oracle 12c Local", "Test server")}
    c.config.set_active_profile_name("Oracle 12c Local")
    c.settings.set("onboarding", {"query": True})
    c.settings.set("guide", {"bookmarks": ["backup"], "recent": ["first-container", "ora-12514"], "last": "first-container", "at": 0})
    return c


def fill(key, p):
    if key == "dashboard":
        p.busy = True
        p._show({"name": "Oracle 12c Local", "engine": {"running": True, "version": "29", "error": ""}, "db_error": "",
                 "containers": [{"name": "oracle12c", "status": "running", "oracle": "12c"}, {"name": "oracle19c-test", "status": "exited", "oracle": "19c"}],
                 "db": {"open_mode": "READ WRITE", "container": "ORCLPDB1", "name": "ORCL", "version": "12.2.0.1.0", "bytes": 5 * GB}})
        p.jobs.set_rows([{"id": str(i), "name": n, "state": s, "started": time.time() - i * 9000} for i, (n, s) in enumerate(
            [("Backup the full database (Oracle 12c Local)", "Completed"), ("Restore HR_20261220.DMP", "Completed with warnings"), ("Validate HR_20261220.DMP", "Completed")])])
    elif key == "sql":
        t = p.tab()
        t.editor.setPlainText("-- names in Khmer\nSELECT id, name, city\nFROM   customers\nWHERE  city = 'ភ្នំពេញ'\nORDER BY id;")
        t._show([("select", {"kind": "query", "columns": ["ID", "NAME", "CITY"], "rows": [(i, n, "ភ្នំពេញ") for i, n in enumerate(("សុខា", "ចាន់ថា", "Dara", "ស្រីមុំ", "Bopha"), 101)],
                             "more": False, "count": 5, "output": "", "warning": "", "seconds": .012}, "")])
    elif key == "containers":
        base = dict(mounts=[], storage="volume", networks="bridge", started="2026-12-28 09:00", id="a1b2c3", mounts_text="oracle12c-data → /opt/oracle/oradata", image="hunsreng/oracle12c:tufu",
                    ports_text="1535→1521", cpu="2.1%", mem="1.9 GB / 4 GB", health="healthy", storage_text="Docker volume")
        p._fill([dict(base, name="oracle12c", status="running", oracle="12c"), dict(base, name="oracle19c-test", status="exited", oracle="19c", health="", cpu="", mem="", image="princetufu/oracle19c:tufu", ports_text="1536→1521")])
        p.table.table.selectRow(0)
    elif key in ("backup", "restore"):
        p.files.set_rows(DUMPS)
        p.files.table.selectRow(2)
        p.who.setText(p.who.text().split(" (folder")[0])
    elif key == "scheduler":
        p.table.set_rows([{"id": "1a2b3c4d", "name": "Every night", "profile": "Oracle 12c Local", "when": "Every day at 22:00", "next": "2026-12-28 22:00", "last_run": datetime.datetime(2026, 12, 27, 22, 0).timestamp(),
                           "last_result": "Completed", "keep": 7, "task": "ok"},
                          {"id": "5e6f7a8b", "name": "Schema HR", "profile": "Oracle 12c Local", "when": "Every week on SUN at 12:30", "next": "2027-01-03 12:30", "last_run": 0, "last_result": "", "keep": 4, "task": "ok"}])
    elif key == "charset":
        p.fine()
        p.info.setText("NLS_CHARACTERSET: AL32UTF8        NLS_NCHAR_CHARACTERSET: AL16UTF16\nNLS_LANGUAGE: AMERICAN        NLS_TERRITORY: AMERICA")
        p.report.addItem("VARCHAR2 and CLOB can store Khmer and all other languages.")
        p.out.setText("Sent and received are the same.")
    elif key == "start":
        for k, (ok, text) in {"docker": (1, "Version 29"), "image": (1, "hunsreng/oracle12c:tufu"), "container": (1, "oracle12c"), "login": (0, "No password is saved for 'Oracle 12c Local'")}.items():
            p.rows[k][0].setText("✓" if ok else "○"), p.rows[k][1].setText(text)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "guide" / "images"
    pages = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] else list(FILES)
    look = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {"style": "solid", "color_mode": "light"}
    lang = sys.argv[4] if len(sys.argv) > 4 else "en"
    w_, h_ = map(int, sys.argv[5].split("x")) if len(sys.argv) > 5 else (1200, 760)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setStyle("Fusion")
    w = MainWindow(context())
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(w_, h_)
    w.show()
    w.set_look(**look)
    w.set_language(lang)

    def spin(seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            time.sleep(.005)
    for key in pages:
        w.go(key)
        spin(.6)
        fill(key, w.pages[key])
        w.set_docker_status({"running": True, "version": "29"})
        for x in list(Toast._open):
            x.hide()
        spin(.25)
        w.grab().save(str(out / f"{FILES[key]}.jpg"), quality=86)
        print("saved", FILES[key], flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
