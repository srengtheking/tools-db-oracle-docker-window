"""Logs, diagnostics, notifications, settings and about."""

import datetime

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QSplitter, QTextBrowser, QVBoxLayout, QWidget

from app import APP_NAME, APP_SUBTITLE, BRAND, __version__
from app.core.paths import data_dir
from app.core.settings import PERFORMANCE
from app.logger import logger
from app.services import diagnostics
from app.ui.theme import C
from app.ui.widgets import Card, DataTable, LogView, Page, PathEdit, button, combo, form, label, open_folder, row, toast, with_actions
from app.utils import get_resource_dir


class LogsPage(Page):
    title, subtitle = "Logs", "Passwords are always hidden"

    def build(self):
        self.action("Open log folder", lambda: self.guard(open_folder, str(logger.get_log_dir())), icon_name="folder")
        self.action("Save as…", self._save, icon_name="file")
        self.level, self.find = combo([("All levels", ""), "INFO", "SUCCESS", "WARNING", "ERROR"]), QLineEdit()
        self.find.setPlaceholderText("Search")
        self.level.currentIndexChanged.connect(lambda _: self.refresh()), self.find.textChanged.connect(lambda _: self.refresh())
        self.add(row(self.level, self.find))
        self.view = self.add(LogView(10000), 1)
        self.timer, self.count = QTimer(self), -1
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)

    def on_show(self, **kw):
        self.refresh()

    def _tick(self):
        if self.isVisible():
            h = logger.get_history()
            if h and (len(h), h[-1]) != self.count:
                self.refresh()

    def refresh(self):
        h, lv, tx = logger.get_history(), self.level.currentData() or "", self.find.text().lower()
        self.count = (len(h), h[-1]) if h else -1
        self.view.setPlainText("\n".join(f"[{a}] [{b}] {c}" for a, b, c in h if (not lv or b == lv) and tx in c.lower()))
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def _save(self):
        from pathlib import Path
        p = QFileDialog.getSaveFileName(self, "Save log", "tufu-log.txt", "Text (*.txt)")[0]
        if p and logger.save_to_custom_file(Path(p)):
            toast(self, f"Saved {p}", "success")


class DiagnosticsPage(Page):
    title, subtitle = "Error Help", "Paste an error or a log, or check the active connection. Checks are read-only."

    def build(self):
        self.action("Check active connection", self._check, "primary", "health")
        split = QSplitter()
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 8, 0)
        self.text = QPlainTextEdit()
        self.text.setProperty("mono", True)
        self.text.setPlaceholderText("Paste an error message or log here, for example ORA-12514")
        self.text.textChanged.connect(self._explain)
        v.addWidget(self.text, 1)
        self.checks = DataTable([("Check", "check"), ("Result", "status"), ("Evidence", "detail")], search=False, status_keys=["status"], empty="Press 'Check active connection'.")
        v.addWidget(self.checks, 2)
        split.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show)
        self.view = QTextBrowser()
        rv.addWidget(self.list, 1), rv.addWidget(self.view, 2)
        rv.addLayout(row(button("Copy error details", lambda: (QApplication.clipboard().setText(self.view.toPlainText()), toast(self, "Copied.")))))
        split.addWidget(right)
        split.setSizes([560, 560])
        self.add(split, 1)
        self.entries = []
        self._explain()

    def on_show(self, text="", **kw):
        if text:
            self.text.setPlainText(text[-200000:])

    def _explain(self):
        t = self.text.toPlainText()
        hits = diagnostics.explain(t)
        self.entries = hits if t.strip() else list(diagnostics.CATALOG)
        self.list.clear()
        self.list.addItems([f"{e.code}   {e.title}" for e in self.entries])
        others = diagnostics.unknown_codes(t)
        if self.entries:
            self.list.setCurrentRow(0)
        else:
            self.view.setPlainText("No known error was found in this text." if t.strip() else "")
        if others:
            self.list.addItem(f"Not in the catalog: {', '.join(others[:10])}")

    def _show(self, i):
        if not 0 <= i < len(self.entries):
            return
        import html
        e, esc = self.entries[i], html.escape
        import re
        lines = [x.strip() for x in self.text.toPlainText().splitlines() if re.search(e.pattern or re.escape(e.code), x, re.I)][:4]
        name = self.ctx.profile().get("container") or "<container>"
        bullets = lambda items: "<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>"
        self.view.setHtml(f"<h3>{esc(e.code)}: {esc(e.title)}</h3>" + (f"<b>Evidence in your text</b>{bullets(esc(logger.scrub(x)) for x in lines)}" if lines else "") +
                          f"<b>Possible causes</b>{bullets(map(esc, e.causes))}<b>What to do</b><p>{esc(e.fix)}</p>" +
                          (f"<b>Commands that show more (read-only)</b>{bullets(f'<code>{esc(c.replace(chr(60) + chr(99) + "ontainer>", name))}</code>' for c in e.commands)}" if e.commands else ""))

    def _check(self):
        prof = self.ctx.profile()
        toast(self, f"Checking '{prof['name']}'…")

        def show(rows):
            self.checks.set_rows(rows)
            bad = "\n".join(f"{r['check']}: {r['detail']}" for r in rows if r["status"] == "fail")
            if bad:
                self.text.setPlainText(bad)
            toast(self, "Problems found." if bad else "No failures found.", "warning" if bad else "success")
        self.run(lambda: diagnostics.run_checks(self.ctx.docker, prof), show)


class NotificationsPage(Page):
    title, subtitle = "Notifications", "Messages from this session"

    def build(self):
        self.action("Clear", self._clear)
        self.table = self.add(DataTable([("Time", "time"), ("Kind", "kind"), ("Message", "text")], status_keys=["kind"], empty="No notifications."), 1)

    def on_show(self, **kw):
        self.win.mark_read()
        self.table.set_rows(list(reversed(self.win.notifications)))

    def _clear(self):
        self.win.notifications.clear()
        self.on_show()


class SettingsPage(Page):
    title, subtitle = "Settings", "Saved on this computer"

    def build(self):
        s = self.ctx.settings
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(14)
        self.add(with_actions(inner, button("Save", self._save, "primary")), 1)
        c = Card("Appearance")
        self.theme, self.lang = combo([("Dark", "dark"), ("Light", "light")], s["theme"]), combo([("English", "en"), ("ភាសាខ្មែរ", "km")], s["language"])
        c.add(form(("Theme", self.theme), ("Language", self.lang)))
        box.addWidget(c)
        d = Card("Performance and tools")
        self.perf, self.docker, self.client = combo(list(PERFORMANCE), None), PathEdit(s["docker_path"], "open", "docker.exe (docker.exe)"), PathEdit(s["oracle_client_dir"], placeholder="Not needed for 12c and 19c")
        self.perf.setCurrentText(s["performance"])
        d.add(form(("Performance mode", self.perf), ("Docker command", self.docker), ("Oracle Client folder", self.client)))
        d.add(label("Low Resource runs one heavy job at a time and refreshes less often. An Oracle Client is only needed for databases older than 12.1 or for encrypted network connections. "
                    "Performance and Oracle Client changes take effect after a restart.", "muted", True))
        box.addWidget(d)
        e = Card("Data")
        e.add(label(f"Settings, logs and job history: {data_dir()}\nPasswords: {'Windows Credential Manager' if self.ctx.config.store.persistent else 'this session only'}", "", True))
        e.add(row(button("Open folder", lambda: self.guard(open_folder, str(data_dir())), icon_name="folder")))
        box.addWidget(e)
        box.addStretch(1)

    def _save(self):
        s = self.ctx.settings
        look = (s["theme"], s["language"])
        for k, v in (("theme", self.theme.currentData()), ("language", self.lang.currentData()), ("performance", self.perf.currentText()), ("docker_path", self.docker.text() or "docker"), ("oracle_client_dir", self.client.text())):
            s.set(k, v)
        self.ctx.docker.docker_path = s["docker_path"]
        toast(self, "Settings saved.", "success")
        if look != (s["theme"], s["language"]):
            QTimer.singleShot(0, self.win.rebuild)


class AboutPage(Page):
    title, subtitle = "About", APP_SUBTITLE

    def build(self):
        import platform
        import oracledb
        import PySide6
        c = Card()
        h = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(get_resource_dir() / "assets" / "image" / "TUFU-DB-Tools-64.png")))
        h.addWidget(logo, 0, Qt.AlignTop)
        h.addWidget(label(f"{APP_NAME} {__version__}\nBy {BRAND}\n\nPython {platform.python_version()} · Qt {PySide6.__version__} · python-oracledb {oracledb.__version__}\n\n"
                          "Oracle is a trademark of Oracle Corporation. Docker is a trademark of Docker, Inc. This application is not made by either company.\n"
                          "Some Oracle features need a license: Advanced Compression, and Diagnostics and Tuning Packs. This application does not use the packs.\n"
                          "Qt is used under the LGPL.", "", True), 1)
        c.add(h)
        self.add(c)
        k = Card("Keyboard shortcuts")
        k.add(label("Ctrl+1 Dashboard    Ctrl+2 Containers    Ctrl+3 Connections    Ctrl+4 SQL Workspace    Ctrl+5 Backup    Ctrl+6 Restore\n"
                    "Ctrl+R or F6 Refresh page    Ctrl+B Show or hide the sidebar    Ctrl+Enter Run statement    F5 Run script", "", True))
        self.add(k)
        self.body.addStretch(1)
