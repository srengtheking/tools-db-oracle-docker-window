"""
Entry point of TUFU DB Tools.

    main.py                      the application
    main.py --classic            the original Tkinter interface (source only)
    main.py --run-schedule ID    one scheduled backup without a window (Windows Task Scheduler)
    main.py --self-test FILE     start hidden, open every page, write the result to FILE (build check)
"""

import ctypes
import os
import sys
import traceback
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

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


def run_classic():
    """The original Tkinter interface: python main.py --classic"""
    import tkinter as tk
    from tkinter import messagebox
    from app.gui import OracleDBToolGUI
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


def run_schedule(schedule_id: str) -> int:
    """No window. The result goes to Job History and the log. Exit code 0 = the backup worked."""
    import time
    from app.core.context import AppContext
    from app.services import scheduler
    ctx = AppContext()
    s = ctx.store.schedule(schedule_id)
    if s and not s["enabled"]:
        logger.info(f"The schedule '{s['name']}' is turned off: nothing was backed up.")
        return 0
    job = ctx.jobs.submit(f"Scheduled backup: {s['name'] if s else schedule_id}", "scheduled backup",
                          lambda j: scheduler.run(j, ctx, schedule_id), meta={"profile": s["profile"] if s else ""})
    while job.ended is None or job.active:
        time.sleep(0.5)
    time.sleep(0.5)
    logger.info(f"Scheduled backup {schedule_id}: {job.state} {job.error}")
    return 0 if job.state.startswith("Completed") else 1


def _test_looks(window, app) -> list:
    """Every style in dark and light, with the pictures that the style sheet needs."""
    from app.core import appearance
    from app.ui import theme
    out = []
    for style in appearance.STYLES:
        for mode in ("dark", "light"):
            try:
                window.set_look(save=False, style=style, color_mode=mode)
                app.processEvents()
                shown = window.grab().toImage()
                missing = sorted({u.split(")")[0] for u in theme.stylesheet().split("url(")[1:] if not Path(u.split(")")[0]).is_file()})
                bright = shown.pixelColor(shown.width() - 30, shown.height() // 2).lightness() > 128
                good = not missing and bright == (mode == "light") and not window.windowIcon().isNull()
                out.append(f"{'ok' if good else 'FAIL'} look {style} {mode}" + (f": missing {missing}" if missing else ""))
            except Exception:
                out.append(f"FAIL look {style} {mode}\n{traceback.format_exc()}")
    return out


def release_schedules() -> int:
    """For the uninstaller: remove the Windows tasks that start this copy. The schedules stay and can be repaired later."""
    from app.services import scheduler
    try:
        for sid, task in scheduler.windows_tasks().items():
            if os.path.normcase(os.path.expandvars((task.get("program") or "").strip('"'))) == os.path.normcase(sys.executable):
                scheduler.unregister(sid)
    except OSError as e:
        logger.warning(str(e))
        return 1
    return 0


def mark_running():
    """The installers look for this name, so they never replace or close the program during a backup."""
    try:
        return ctypes.windll.kernel32.CreateMutexW(None, False, "TUFU-DB-Tools-running")
    except (AttributeError, OSError):
        return None


def self_test(report: str) -> int:
    """Open every page of the packaged application, so a missing module shows up at build time."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    lines, ok = [], True
    try:
        from PySide6.QtWidgets import QApplication
        from app.core.context import AppContext
        from app.ui.main_window import PAGES, MainWindow
        app = QApplication.instance() or QApplication(sys.argv[:1])
        window = MainWindow(AppContext(legacy_config=Path('no-legacy-config')))
        window.show()
        for key in PAGES:
            try:
                window.go(key)
                app.processEvents()
                lines.append(f"ok {key}")
            except Exception:
                ok = False
                lines.append(f"FAIL {key}\n{traceback.format_exc()}")
        lines += _test_looks(window, app)
        # Settings of the beta: the mode is kept, the rest starts with defaults
        import tempfile
        from app.core.settings import Settings
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / "settings.json"
            old.write_text('{"theme": "light", "page_size": 77}', encoding="utf-8")
            s = Settings(old)
            good = (s["appearance"]["color_mode"], s["appearance"]["style"], s["page_size"]) == ("light", "solid", 77)
            lines.append(f"{'ok' if good else 'FAIL'} settings of an older version")
        ok = ok and not any(line.startswith("FAIL") for line in lines)
        window.close()
        # The Oracle driver loads its parts only when it connects: a closed port is enough to prove they are packaged
        from app.services import oracle_service as ora
        try:
            ora.connect({"host": "127.0.0.1", "port": 1, "service": "X", "username": "x", "password": "x", "timeout": 3})
        except ora.OracleError as e:
            driver = "DPY-6005" in str(e)   # "cannot connect": everything was loaded
            ok = ok and driver
            lines.append(f"{'ok' if driver else 'FAIL'} oracle driver: {str(e).splitlines()[0]}")
        # Optional: TUFU_SELFTEST_PROFILE = JSON file with a test database, to prove a real login
        if os.environ.get("TUFU_SELFTEST_PROFILE"):
            import json
            info = ora.test(json.loads(Path(os.environ["TUFU_SELFTEST_PROFILE"]).read_text(encoding="utf-8")))
            lines.append(f"ok real login: Oracle {info['version']}, {info['open_mode']}, {info['charset']}")
    except Exception:
        ok = False
        lines.append(traceback.format_exc())
    Path(report).write_text("\n".join(lines + ["PASS" if ok else "FAILED"]), encoding="utf-8")
    os._exit(0 if ok else 1)


def main() -> int:
    args = sys.argv[1:]
    if "--release-schedules" in args:
        return release_schedules()
    if "--self-test" not in args:
        mark_running()
    if "--run-schedule" in args:
        return run_schedule(args[args.index("--run-schedule") + 1])
    if "--self-test" in args:
        return self_test(args[args.index("--self-test") + 1])
    if "--classic" in args:
        run_classic()
        return 0

    from PySide6.QtWidgets import QApplication, QMessageBox
    from app import APP_NAME, BRAND
    from app.core.context import AppContext
    from app.ui.main_window import MainWindow
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("tufu.dbtools.oracle.v2")
    except (AttributeError, OSError):
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(BRAND)
    app.setStyle("Fusion")

    def crash(kind, value, tb):
        logger.error("Unhandled exception:\n" + "".join(traceback.format_exception(kind, value, tb)))
        QMessageBox.warning(None, APP_NAME, f"An unexpected error occurred:\n\n{logger.scrub(value)}\n\nDetails are in System Logs.")
    sys.excepthook = crash

    ctx = AppContext()
    window = MainWindow(ctx)
    window.show()
    if ctx.config.imported_from:
        window.notify(f"Your connections were imported from {ctx.config.imported_from}. Passwords are now in Windows Credential Manager. "
                      "The old file was not changed and still contains them: delete it when you no longer need it.", "warning")
    if ctx.interrupted:
        window.notify(f"{ctx.interrupted} job(s) did not finish because the application closed. See Job History.", "warning")
    window.check_schedules()
    code = app.exec()
    # Worker threads may still wait for Docker or Oracle: do not keep the process alive for them
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
