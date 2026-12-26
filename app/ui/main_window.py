"""Main window: header, sidebar, pages, status bar and notifications."""

import datetime

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QSplitter, QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from app import APP_NAME, APP_SUBTITLE, BRAND, __version__
from app.logger import logger
from app.ui import i18n, theme
from app.ui.i18n import t
from app.ui.pages import backup_pages as bp
from app.ui.pages import docker_pages as dp
from app.ui.pages import oracle_pages as op
from app.ui.pages import system_pages as sp
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.sql_page import SqlPage
from app.ui.pages.wizard import WizardPage
from app.ui.widgets import Toast, combo, confirm, label
from app.utils import get_resource_dir

# (title, icon, page key, arguments for the page)
NAV = [
    ("Overview", [("Dashboard", "dashboard", "dashboard", {})]),
    ("Docker Management", [("Containers", "container", "containers", {}), ("Create Container", "add", "create", {}), ("Docker Images", "image", "images", {}), ("Import Image", "import", "images", {"do": "import"}),
                           ("Pull Image", "download", "images", {"do": "pull"}), ("Volumes", "volume", "volumes", {}), ("Networks", "network", "networks", {}), ("Docker Settings", "settings", "engine", {})]),
    ("Oracle Database", [("Database Connections", "plug", "connections", {}), ("Database Explorer", "tree", "explorer", {}), ("Users and Schemas", "users", "users", {}), ("Tablespaces", "database", "tablespaces", {}),
                         ("SQL Workspace", "sql", "sql", {}), ("Database Health", "health", "health", {}), ("Character Set and Unicode", "text", "charset", {})]),
    ("Backup and Restore", [("Backup Database", "backup", "backup", {}), ("Restore Database", "restore", "restore", {}), ("Dump File Manager", "file", "dumps", {}), ("Schema Migration", "migrate", "migration", {}),
                            ("Backup Scheduler", "clock", "scheduler", {}), ("Job History", "history", "jobs", {})]),
    ("Monitoring", [("Docker Resource Monitor", "chart", "dockermon", {}), ("Active Sessions", "session", "dbmon", {"tab": "sessions"}), ("Storage Monitor", "volume", "dbmon", {"tab": "storage"}),
                    ("Archive Log Monitor", "archive", "dbmon", {"tab": "archive"}), ("Performance Monitor", "speed", "dbmon", {"tab": "performance"})]),
    ("System", [("System Logs", "log", "logs", {}), ("Error Diagnostics", "alert", "diagnostics", {}), ("Notifications", "bell", "notifications", {}), ("Settings", "settings", "settings", {}), ("About TUFU DB Tools", "info", "about", {})]),
]
PAGES = {"dashboard": DashboardPage, "containers": dp.ContainersPage, "create": WizardPage, "images": dp.ImagesPage, "volumes": dp.VolumesPage, "networks": dp.NetworksPage, "engine": dp.EnginePage,
         "connections": op.ConnectionsPage, "explorer": op.ExplorerPage, "users": op.UsersPage, "tablespaces": op.TablespacesPage, "sql": SqlPage, "health": op.HealthPage, "charset": op.CharsetPage,
         "backup": bp.BackupPage, "restore": bp.RestorePage, "dumps": bp.DumpsPage, "migration": bp.MigrationPage, "scheduler": bp.SchedulerPage, "jobs": bp.JobsPage,
         "dockermon": dp.DockerMonitorPage, "dbmon": op.DbMonitorPage, "logs": sp.LogsPage, "diagnostics": sp.DiagnosticsPage, "notifications": sp.NotificationsPage, "settings": sp.SettingsPage, "about": sp.AboutPage}


class JobBridge(QObject):
    """Moves job events from worker threads to the UI thread."""
    event = Signal(object, str)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.notifications, self.unread, self.children_windows = ctx, [], 0, []
        self.pages, self.docker_info, self.oracle_info, self.current = {}, None, None, ("dashboard", {})
        self.setWindowTitle(f"{APP_NAME} - {APP_SUBTITLE}")
        self.setWindowIcon(QIcon(str(get_resource_dir() / "assets" / "image" / "TUFU-DB-Tools-app.ico")))
        self.resize(1360, 840)
        self.setMinimumSize(1000, 640)
        self.bridge = JobBridge()
        self.bridge.event.connect(self._job_event, Qt.QueuedConnection)
        ctx.jobs.subscribe(lambda job, what: self.bridge.event.emit(job, what) if what != "log" else None)
        keys = {"Ctrl+1": "dashboard", "Ctrl+2": "containers", "Ctrl+3": "connections", "Ctrl+4": "sql", "Ctrl+5": "backup", "Ctrl+6": "restore"}
        for k, page in keys.items():
            QShortcut(QKeySequence(k), self, activated=lambda p=page: self.go(p))
        for k in ("Ctrl+R", "F6"):
            QShortcut(QKeySequence(k), self, activated=self._refresh)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._toggle_side)
        self._build()

    # ---- layout
    def _build(self):
        s = self.ctx.settings
        theme.use(s["theme"])
        i18n.set_language(s["language"])
        app = QApplication.instance()
        app.setPalette(theme.palette())
        app.setStyleSheet(theme.stylesheet())
        root = QWidget()
        root.setObjectName("workspace")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._header())
        self.split = QSplitter()
        self.split.setHandleWidth(3)
        self.side = self._sidebar()
        self.stack = QStackedWidget()
        self.split.addWidget(self.side), self.split.addWidget(self.stack)
        self.split.setCollapsible(0, False), self.split.setCollapsible(1, False)
        self.split.setStretchFactor(1, 1)
        v.addWidget(self.split, 1)
        v.addWidget(self._status())
        self.setCentralWidget(root)
        self._apply_side()
        self.go(self.current[0], **self.current[1])

    def _tool(self, icon_name, tip, fn):
        b = QToolButton()
        b.setIcon(theme.icon(icon_name))
        b.setIconSize(QSize(19, 19))
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.clicked.connect(lambda *_: fn())
        return b

    def _header(self):
        f = QFrame()
        f.setObjectName("header")
        h = QHBoxLayout(f)
        h.setContentsMargins(10, 7, 14, 7)
        h.setSpacing(10)
        h.addWidget(self._tool("menu", "Show or hide the sidebar (Ctrl+B)", self._toggle_side))
        logo = QLabel()
        pm = QPixmap(str(get_resource_dir() / "assets" / "image" / "TUFU-DB-Tools-64.png"))
        pm.setDevicePixelRatio(2)
        logo.setPixmap(pm)
        h.addWidget(logo)
        name = QVBoxLayout()
        name.setSpacing(0)
        a, b = label(APP_NAME), label(t(APP_SUBTITLE), "muted")
        a.setObjectName("brand")
        name.addWidget(a), name.addWidget(b)
        h.addLayout(name)
        h.addStretch(1)
        h.addWidget(label("Connection", "muted"))
        self.profile = combo([])
        self.profile.setMinimumWidth(230)
        self.profile.setToolTip("Active database connection")
        self.profile.currentTextChanged.connect(self._profile_changed)
        h.addWidget(self.profile)
        self.docker_dot = label("Docker: …", "muted")
        h.addWidget(self.docker_dot)
        self.bell = self._tool("bell", "Notifications", lambda: self.go("notifications"))
        self.bell.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        h.addWidget(self.bell)
        h.addWidget(self._tool("sun", "Switch between dark and light", self._toggle_theme))
        h.addWidget(self._tool("settings", "Settings", lambda: self.go("settings")))
        self.reload_profiles()
        self.mark_read(False)
        return f

    def _sidebar(self):
        f = QFrame()
        f.setObjectName("sidebar")
        v = QVBoxLayout(f)
        v.setContentsMargins(6, 8, 6, 8)
        self.nav = QTreeWidget()
        self.nav.setObjectName("nav")
        self.nav.setHeaderHidden(True)
        self.nav.setIndentation(8)
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for group, items in NAV:
            g = QTreeWidgetItem(self.nav, [t(group)])
            g.setFlags(Qt.ItemIsEnabled)
            font = g.font(0)
            font.setBold(True)
            g.setFont(0, font)
            g.setData(0, Qt.UserRole + 1, t(group))
            for title, ic, key, args in items:
                it = QTreeWidgetItem(g, [t(title)])
                it.setIcon(0, theme.icon(ic))
                it.setToolTip(0, t(title))
                it.setData(0, Qt.UserRole, (key, args))
                it.setData(0, Qt.UserRole + 1, t(title))
            g.setExpanded(True)
        self.nav.itemClicked.connect(self._nav_clicked)
        self.nav.itemActivated.connect(self._nav_clicked)
        v.addWidget(self.nav, 1)
        self.mark = label(BRAND)
        self.mark.setObjectName("watermark")
        self.mark.setAlignment(Qt.AlignCenter)
        v.addWidget(self.mark)
        return f

    def _status(self):
        f = QFrame()
        f.setObjectName("statusbar")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 4, 14, 4)
        h.setSpacing(22)
        self.s_docker, self.s_oracle, self.s_jobs = QLabel("Docker: checking…"), QLabel("Oracle: checking…"), QLabel("")
        for w in (self.s_docker, self.s_oracle, self.s_jobs):
            w.setTextFormat(Qt.PlainText)
            h.addWidget(w)
        h.addStretch(1)
        h.addWidget(QLabel(f"{BRAND}  ·  {__version__}"))
        self._jobs_text()
        return f

    def _toggle_side(self):
        self.ctx.settings.set("sidebar_collapsed", not self.ctx.settings["sidebar_collapsed"])
        self._apply_side()

    def _apply_side(self):
        small = self.ctx.settings["sidebar_collapsed"]
        for i in range(self.nav.topLevelItemCount()):
            g = self.nav.topLevelItem(i)
            g.setText(0, "" if small else g.data(0, Qt.UserRole + 1))
            g.setSizeHint(0, QSize(10, 8) if small else QSize())
            for j in range(g.childCount()):
                g.child(j).setText(0, "" if small else g.child(j).data(0, Qt.UserRole + 1))
        self.nav.setRootIsDecorated(False)
        self.mark.setVisible(not small)
        self.side.setMinimumWidth(58 if small else 200)
        self.side.setMaximumWidth(58 if small else 380)
        self.split.setSizes([58 if small else 250, 1100])

    def _toggle_theme(self):
        if self._may_rebuild():
            self.ctx.settings.set("theme", "light" if self.ctx.settings["theme"] == "dark" else "dark")
            self.rebuild(True)

    def _may_rebuild(self):
        sql = self.pages.get("sql")
        if sql and (sql.pending() or any(sql.tabs.widget(i).editor.toPlainText().strip() for i in range(sql.tabs.count()))):
            return confirm(self, "Change the look now?", "Open SQL tabs are closed and uncommitted changes are rolled back. Save your SQL first.", "Change now", True)
        return True

    def rebuild(self, checked=False):
        """Create the interface again with the new theme or language. Running jobs continue."""
        if not checked and not self._may_rebuild():
            return self.notify("The new look is used the next time you start the application.")
        self._close_sql()
        self.pages = {}
        self._build()
        self.set_docker_status(self.docker_info)
        if self.oracle_info:
            self.set_oracle_status(*self.oracle_info)

    # ---- navigation
    def _nav_clicked(self, it, _=0):
        d = it.data(0, Qt.UserRole)
        if d:
            self.go(d[0], **d[1])
        elif not self.ctx.settings["sidebar_collapsed"]:
            it.setExpanded(not it.isExpanded())

    def go(self, key, **args):
        """Open a page. It is created the first time it is needed."""
        if key not in self.pages:
            self.pages[key] = PAGES[key](self.ctx, self)
            self.stack.addWidget(self.pages[key])
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.current = (key, {k: v for k, v in args.items() if k == "tab"})
        best = None
        for i in range(self.nav.topLevelItemCount()):
            for j in range(self.nav.topLevelItem(i).childCount()):
                it = self.nav.topLevelItem(i).child(j)
                k, a = it.data(0, Qt.UserRole)
                if k == key and (best is None or a == self.current[1]):
                    best = it
        if best:
            self.nav.setCurrentItem(best)
        page.on_show(**args)

    def _refresh(self):
        self.stack.currentWidget().refresh()

    # ---- state shown around the pages
    def reload_profiles(self):
        self.profile.blockSignals(True)
        self.profile.clear()
        for n, p in self.ctx.config.get_all_profiles().items():
            self.profile.addItem(n, n)
        self.profile.setCurrentText(self.ctx.active_name)
        self.profile.blockSignals(False)
        prod = self.ctx.profile().get("environment") == "Production"
        self.profile.setStyleSheet(f"border: 2px solid {theme.C['error']};" if prod else "")
        self.profile.setToolTip("PRODUCTION database" if prod else "Active database connection")

    def _profile_changed(self, name):
        if name and name != self.ctx.active_name:
            self.ctx.profiles.switch_profile(name)
            self.reload_profiles()
            self.s_oracle.setText("Oracle: not checked")
            page = self.stack.currentWidget()
            if self.current[0] not in ("sql", "create", "settings"):
                page.on_show()

    def set_docker_status(self, e):
        if not e:
            return
        self.docker_info = e
        up = e["running"]
        self.s_docker.setText(f"Docker: {'running ' + e['version'] if up else 'not running'}")
        self.docker_dot.setText(f"●  Docker {'running' if up else 'stopped'}")
        self.docker_dot.setStyleSheet(f"color: {theme.C['ok' if up else 'error']};")

    def set_oracle_status(self, info, error=""):
        self.oracle_info = (info, error)
        self.s_oracle.setText(f"Oracle: {self.ctx.active_name} · {info['open_mode'] or 'connected'}" if info else "Oracle: not connected")
        self.s_oracle.setToolTip(error)

    def _jobs_text(self):
        a = self.ctx.jobs.active()
        self.s_jobs.setText(f"{t('Active jobs')}: {len(a)}" + (f" · {a[0].name}: {a[0].operation}"[:110] if a else ""))

    def _job_event(self, job, what):
        self._jobs_text()
        if what == "done":
            kind = {"Completed": "success", "Completed with warnings": "warning", "Cancelled": "warning"}.get(job.state, "error")
            self.notify(f"{job.name}: {job.state}" + (f"\n{job.error}" if job.error else ""), kind)
            if not self.isActiveWindow():
                QApplication.alert(self, 0)

    def notify(self, text, kind="info"):
        text = logger.scrub(text)
        self.notifications.append({"time": f"{datetime.datetime.now():%H:%M:%S}", "kind": kind, "text": text})
        del self.notifications[:-300]
        if kind in ("error", "warning"):
            self.unread += 1
        self.bell.setText(str(self.unread) if self.unread else "")
        Toast(self, text, kind)

    def mark_read(self, reset=True):
        if reset:
            self.unread = 0
        self.bell.setText(str(self.unread) if self.unread else "")

    # ---- closing
    def _close_sql(self):
        sql = self.pages.get("sql")
        if sql:
            for i in range(sql.tabs.count()):
                sql.tabs.widget(i).close_session()

    def closeEvent(self, e):
        active, sql = self.ctx.jobs.active(), self.pages.get("sql")
        if active and not confirm(self, "Jobs are still running", "\n".join(j.name for j in active[:6]) + "\n\nClosing stops following them, and they are marked as interrupted. A backup or restore may continue inside Oracle.",
                                  "Close anyway", True):
            return e.ignore()
        if sql and sql.pending() and not confirm(self, "Discard uncommitted changes?", "Changes that are not committed in the SQL Workspace are rolled back.", "Close and discard", True):
            return e.ignore()
        for w in self.children_windows:
            try:
                w.close()
            except RuntimeError:
                pass
        self._close_sql()
        e.accept()
