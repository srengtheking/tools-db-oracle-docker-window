"""Dashboard: every number is measured when the page refreshes."""

import datetime
import shutil

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from app.services import oracle_service as ora
from app.services.docker_service import CpuMeter, host_resources
from app.ui.i18n import t
from app.ui.theme import C, icon, status_color
from app.ui.widgets import Card, DataTable, Page, button, label, row, scroll
from app.utils import format_bytes


def when(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "-"


class Stat(Card):
    def __init__(self, title):
        super().__init__()
        self.box.setSpacing(2)
        self.add(label(t(title), "muted"))
        self.value = self.add(label("…", "value"))
        self.value.setMinimumHeight(30)
        self.detail = self.add(label("", "muted"))
        self.box.setContentsMargins(18, 10, 18, 10)
        self.setFixedHeight(98)
        self.setMinimumWidth(140)
        self.detail.setMinimumWidth(1)

    def show_(self, value, detail="", state=""):
        self.value.setText(str(value))
        self.full = " ".join(str(detail).split())
        self.setToolTip(self.full)
        self._fit()
        self.value.setStyleSheet(f"color: {status_color(state)};" if state else "")

    def _fit(self):
        self.detail.setText(self.detail.fontMetrics().elidedText(getattr(self, "full", ""), Qt.ElideRight, max(40, self.width() - 34)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class Meter(QWidget):
    """One measured value with a bar."""
    def __init__(self, title):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.value, self.bar = label("…"), QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        v.addLayout(row(label(t(title), "muted"), None, self.value, stretch=False))
        v.addWidget(self.bar)

    def show_(self, percent, text, warn=False):
        self.bar.setValue(int(percent or 0))
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {C['warning']};" if warn else "")


class DashboardPage(Page):
    title = "Dashboard"
    subtitle = "Your database at a glance"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.cpu, self.busy, self.fix = CpuMeter(), False, None
        go = self.win.go
        # Scrolls on small windows instead of squeezing the cards
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 6, 0)
        box.setSpacing(16)
        self.add(scroll(inner), 1)

        # The one thing to do next
        self.next = Card()
        self.next_icon, self.next_head, self.next_text = QLabel(), label("Checking…", "heading"), label("Reading Docker and Oracle.", "muted", True)
        words = QVBoxLayout()
        words.setSpacing(3)
        words.addWidget(self.next_head), words.addWidget(self.next_text)
        self.next_button = button("", lambda: self.fix and self.fix(), "primary")
        self.next_button.hide()
        h = QHBoxLayout()
        h.setSpacing(16)
        h.addWidget(self.next_icon), h.addLayout(words, 1), h.addWidget(self.next_button)
        self.next.add(h)
        box.addWidget(self.next)

        names = ["Database", "Database size", "Last backup", "Docker"]
        self.stats = {n: Stat(n) for n in names}
        box.addLayout(self._grid([self.stats[n] for n in names]))
        box.addLayout(self._grid([
            self._tile("Back up", "Save the database to a file", "backup", lambda: go("backup")),
            self._tile("Restore", "Load a dump file", "restore", lambda: go("restore")),
            self._tile("Write SQL", "Run queries and scripts", "sql", lambda: go("sql")),
            self._tile("New database", "Create an Oracle container", "add", lambda: go("create"))]))

        low = QHBoxLayout()
        low.setSpacing(16)
        recent = Card("Recent activity")
        self.jobs = DataTable([("Job", "name"), ("State", "state"), ("Started", "started", when)],
                              search=False, status_keys=["state"], empty="No jobs yet. Backups, restores and new databases appear here.", fit=True)
        self.jobs.activated.connect(lambda r: go("jobs", job=r["id"]))
        self.jobs.setMinimumHeight(190)
        self.jobs.setMinimumWidth(300)
        recent.add(self.jobs)
        pc = Card("This computer")
        self.meters = {n: pc.add(Meter(n)) for n in ("Processor", "Memory", "Disk space")}
        pc.box.setSpacing(16)
        pc.box.addStretch(1)
        low.addWidget(recent, 5), low.addWidget(pc, 3)
        box.addLayout(low, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(self.ctx.settings.perf["refresh"] * 1000)

    def _grid(self, widgets):
        g = QGridLayout()
        g.setSpacing(16)
        for i, w in enumerate(widgets):
            g.addWidget(w, 0, i)
            g.setColumnStretch(i, 1)
        return g

    def _tile(self, title, text, icon_name, fn):
        b = button("", fn, "tile")
        b.setAccessibleName(t(title))
        h = QHBoxLayout(b)
        h.setContentsMargins(16, 10, 12, 10)
        h.setSpacing(14)
        pic, words = QLabel(), QVBoxLayout()
        pic.setPixmap(icon(icon_name, C["accent"]).pixmap(22, 22))
        words.setSpacing(1)
        words.addWidget(label(t(title), "heading")), words.addWidget(label(text, "muted"))
        h.addWidget(pic), h.addLayout(words, 1)
        for w in b.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            w.setMinimumWidth(1)
        return b

    def on_show(self, **kw):
        self.refresh()

    def _tick(self):
        if self.isVisible() and not self.window().isMinimized():
            self.refresh()

    def refresh(self):
        self._local()
        if self.busy:
            return
        self.busy = True
        prof = self.ctx.profile()

        def work():
            d = self.ctx.docker
            out = {"name": prof.get("name", ""), "engine": d.engine_info(), "containers": [], "db": None, "db_error": ""}
            if out["engine"]["running"]:
                out["containers"] = d.containers()
            try:
                with ora.session(prof, 20) as s:
                    out["db"] = ora.database_info(s)
                    out["db"]["bytes"] = (s.optional("SELECT SUM(bytes) b FROM dba_data_files") or [{}])[0].get("b")
            except (ora.OracleError, ValueError) as e:
                out["db_error"] = str(e)
            return out
        self.run(work, self._show, lambda e: self._show(None, str(e)))

    def _advise(self, kind, head, text, action="", fn=None):
        color = {"ok": C["ok"], "warning": C["warning"], "error": C["error"]}[kind]
        self.next_icon.setPixmap(icon("check" if kind == "ok" else "alert", color, 28).pixmap(28, 28))
        self.next_head.setText(head), self.next_text.setText(text)
        self.next_button.setText(t(action))
        self.next_button.setVisible(bool(action))
        self.fix = fn

    def _next_step(self, d):
        """The most useful thing to do now, from what was really measured."""
        prof, name, go = self.ctx.profile(), self.ctx.active_name, self.win.go
        box = next((c for c in d["containers"] if c["name"] == prof.get("container")), None)
        if not d["engine"]["running"] and prof.get("container"):
            return self._advise("error", "Docker is not running", "Your database runs inside Docker. Open Docker Desktop and wait a minute.", "Open Docker Desktop", self._start_docker)
        if d["db"]:
            last = prof.get("last_backup") or ""
            if not last:
                return self._advise("warning", f"{name} is ready, but this app has not backed it up yet", "Make a backup now, so you can always go back.", "Back up now", lambda: go("backup"))
            try:
                days = (datetime.datetime.now() - datetime.datetime.fromisoformat(last[:19])).days
            except ValueError:
                days = 0
            if days >= 7:
                return self._advise("warning", f"The last backup is {days} days old", f"{name} is ready. A fresh backup keeps your recent work safe.", "Back up now", lambda: go("backup"))
            return self._advise("ok", f"{name} is ready", "Connected, and backed up in the last 7 days.")
        if box and box["status"] != "running":
            return self._advise("warning", f"The database container is {'paused' if box['status'] == 'paused' else 'stopped'}", f"Start {box['name']} to use {name}. Oracle needs a minute to open.",
                                "" if box["status"] == "paused" else "Start database", self._start_db)
        if not prof.get("password") and prof.get("username"):
            return self._advise("warning", f"Enter the password for {name}", "It is kept in Windows Credential Manager, so you enter it only once.", "Enter password", lambda: go("connections", password=True))
        self._advise("error", f"Cannot connect to {name}" if name else "No database is connected", d["db_error"].splitlines()[0][:200], "Open connection", lambda: go("connections"))

    def _show(self, d, error=""):
        self.busy = False
        s = self.stats
        if d is None:
            s["Docker"].show_("Unknown", error, "warning")
            return self._advise("error", "The status could not be read", error)
        if d["name"] != self.ctx.profile().get("name", ""):
            return self.refresh()   # another connection was chosen while this was read
        e, i = d["engine"], d["db"]
        self.win.set_docker_status(e)
        boxes = d["containers"]
        up = sum(c["status"] == "running" for c in boxes)
        s["Docker"].show_("Running" if e["running"] else "Not running", f"{up} of {len(boxes)} containers running" if e["running"] else e["error"], "running" if e["running"] else "fail")
        if i:
            s["Database"].show_("Connected", f"{i['container'] or i['name']} · Oracle {i['version']} · {(i['open_mode'] or '').lower()}", "running")
            s["Database size"].show_(format_bytes(i["bytes"]) if i.get("bytes") else "-", "All data files" if i.get("bytes") else "Not visible to this user")
        else:
            s["Database"].show_("Not connected", self.ctx.active_name, "warning")
            s["Database size"].show_("-", "Needs a connection")
        self.win.set_oracle_status(i, d["db_error"])
        self._next_step(d)

    def _local(self):
        r, m = host_resources(), self.meters
        pct = self.cpu.percent()
        m["Processor"].show_(pct, f"{pct:.0f}%" if pct is not None else "…")
        m["Memory"].show_(r["ram_percent"], f"{format_bytes(r['ram_free'])} free of {format_bytes(r['ram_total'])}", r["ram_percent"] > 90)
        folder = self.ctx.profile().get("windows_dump_path") or "C:\\"
        drive = folder[:3] if folder[1:3] == ":\\" else "C:\\"
        try:
            u = shutil.disk_usage(drive)
            m["Disk space"].show_(100 * u.used / u.total, f"{format_bytes(u.free)} free on {drive}", u.free < u.total * 0.1)
        except OSError:
            m["Disk space"].show_(0, f"{drive} is not available")
        last = self.ctx.profile().get("last_backup") or ""
        self.stats["Last backup"].show_(last[:10] or "Never", last[11:16] or "Made with this app")
        self.jobs.set_rows(self.ctx.store.jobs(20))

    def _start_docker(self):
        self.guard(self.ctx.docker.start_desktop)
        self.win.notify("Docker Desktop is opening. This page updates by itself.")

    def _start_db(self):
        name = self.ctx.profile().get("container")
        self.win.notify(f"Starting {name}…")
        self.run(lambda: self.ctx.docker.container_action("start", name),
                 lambda _: (self.win.notify(f"Container {name} started. Oracle needs a minute to open.", "success"), self.refresh()))
