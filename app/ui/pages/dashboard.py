"""Dashboard: every number is measured when the page refreshes."""

import datetime
import shutil

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from app.services import oracle_service as ora
from app.services.docker_service import CpuMeter, host_resources
from app.ui.i18n import t
from app.ui.theme import status_color
from app.ui.widgets import Card, DataTable, Page, button, label, open_folder, row, scroll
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
        self.box.setContentsMargins(14, 8, 14, 8)
        self.setFixedHeight(92)
        self.setMinimumWidth(170)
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


class DashboardPage(Page):
    title = "Dashboard"
    subtitle = "Live status of Docker, Oracle and this computer"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.cpu, self.busy = CpuMeter(), False
        grid = QGridLayout()
        grid.setSpacing(12)
        names = ["Docker engine", "Containers", "Oracle containers", "Database connection",
                 "Docker images", "Processor", "Memory", "Disk space",
                 "Database storage", "Active jobs", "Last backup", "Recent errors"]
        self.stats = {n: Stat(n) for n in names}
        for i, n in enumerate(names):
            grid.addWidget(self.stats[n], i // 4, i % 4)
        for c in range(4):
            grid.setColumnStretch(c, 1)
        # Scrolls on small windows instead of squeezing the cards
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 6, 0)
        box.setSpacing(12)
        self.add(scroll(inner), 1)
        box.addLayout(grid)

        quick = Card("Quick actions")
        go = self.win.go
        quick.add(row(button("Create Oracle Container", lambda: go("create"), "primary", "add"),
                      button("Import Docker Image", lambda: go("images", do="import"), icon_name="import"),
                      button("Start Database", self._start_db, icon_name="play"),
                      button("Connect Database", lambda: go("connections"), icon_name="plug")))
        quick.add(row(button("New Backup", lambda: go("backup"), icon_name="backup"),
                      button("Restore Database", lambda: go("restore"), icon_name="restore"),
                      button("Open Dump Folder", lambda: self.guard(open_folder, self.ctx.profile().get("windows_dump_path")), icon_name="folder"),
                      button("Run Health Check", lambda: go("health"), icon_name="health")))
        box.addWidget(quick)
        recent = Card("Recent activity")
        self.jobs = DataTable([("Job", "name"), ("State", "state"), ("Started", "started", when), ("Details", "error")],
                              search=False, status_keys=["state"], empty="No jobs yet. Backups, restores and new containers appear here.")
        self.jobs.activated.connect(lambda r: go("jobs", job=r["id"]))
        recent.add(self.jobs)
        box.addWidget(recent, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(self.ctx.settings.perf["refresh"] * 1000)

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
            out = {"engine": d.engine_info(), "containers": [], "images": [], "db": None, "db_error": ""}
            if out["engine"]["running"]:
                out["containers"], out["images"] = d.containers(), d.images()
            try:
                with ora.session(prof, 20) as s:
                    out["db"] = ora.database_info(s)
                    out["db"]["bytes"] = (s.optional("SELECT SUM(bytes) b FROM dba_data_files") or [{}])[0].get("b")
            except (ora.OracleError, ValueError) as e:
                out["db_error"] = str(e)
            return out
        self.run(work, self._show, lambda e: self._show(None, str(e)))

    def _show(self, d, error=""):
        self.busy = False
        s = self.stats
        if d is None:
            s["Docker engine"].show_("Unknown", error, "warning")
            return
        e = d["engine"]
        s["Docker engine"].show_(f"Running {e['version']}" if e["running"] else "Not running",
                                 e.get("os") or e["error"], "running" if e["running"] else "fail")
        self.win.set_docker_status(e)
        box = d["containers"]
        up = sum(c["status"] == "running" for c in box)
        s["Containers"].show_(len(box) if e["running"] else "-", f"{up} running, {len(box) - up} stopped" if e["running"] else "")
        o = [c for c in box if c["oracle"]]
        s["Oracle containers"].show_(f"{sum(c['status'] == 'running' for c in o)} of {len(o)} running" if o else "None",
                                     "\n".join(f"{c['oracle']} {c['name']}: {c['health'] or c['status']}" for c in o[:3]))
        s["Docker images"].show_(len(d["images"]) if e["running"] else "-", f"{sum(bool(i['oracle']) for i in d['images'])} Oracle")
        if d["db"]:
            i = d["db"]
            s["Database connection"].show_(i["open_mode"] or "Connected", f"{self.ctx.active_name} · {i['container'] or i['name']} · {i['version']}", "running")
            s["Database storage"].show_(format_bytes(i["bytes"]) if i.get("bytes") else "-", "Size of all datafiles")
        else:
            s["Database connection"].show_("Not connected", d["db_error"].splitlines()[0][:120], "fail")
            s["Database storage"].show_("-", "Needs a connection")
        self.win.set_oracle_status(d["db"], d["db_error"])

    def _local(self):
        s, r = self.stats, host_resources()
        pct = self.cpu.percent()
        s["Processor"].show_(f"{pct:.0f}%" if pct is not None else "…", f"{r['cpus']} logical CPUs")
        s["Memory"].show_(f"{r['ram_percent']}% used", f"{format_bytes(r['ram_free'])} free of {format_bytes(r['ram_total'])}",
                          "warning" if r["ram_percent"] > 90 else "")
        folder = self.ctx.profile().get("windows_dump_path") or "C:\\"
        drive = folder[:3] if folder[1:3] == ":\\" else "C:\\"
        try:
            u = shutil.disk_usage(drive)
            s["Disk space"].show_(format_bytes(u.free), f"free on {drive} of {format_bytes(u.total)}", "warning" if u.free < u.total * 0.1 else "")
        except OSError:
            s["Disk space"].show_("-", f"{drive} is not available")
        jobs, active = self.ctx.store.jobs(50), self.ctx.jobs.active()
        s["Active jobs"].show_(len(active), f"{sum('backup' in j.kind for j in active)} backup, {sum(j.kind == 'restore' for j in active)} restore")
        last = max(((p.get("last_backup") or "", n) for n, p in self.ctx.config.get_all_profiles().items()), default=("", ""))
        s["Last backup"].show_(last[0][:16] or "Never", last[1] if last[0] else "")
        week = datetime.datetime.now().timestamp() - 7 * 86400
        bad = [j for j in jobs if j["state"] in ("Failed", "Interrupted") and (j["started"] or 0) > week]
        s["Recent errors"].show_(len(bad), "failed jobs in the last 7 days", "fail" if bad else "")
        self.jobs.set_rows(jobs[:20])

    def _start_db(self):
        name = self.ctx.profile().get("container")
        if not name:
            return self.win.notify("The active connection has no Docker container.", "warning")
        self.win.notify(f"Starting {name}…")
        self.run(lambda: self.ctx.docker.container_action("start", name),
                 lambda _: (self.win.notify(f"Container {name} started. Oracle needs a minute to open.", "success"), self.refresh()))
