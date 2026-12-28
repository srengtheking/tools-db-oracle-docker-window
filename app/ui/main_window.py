"""Main window: header, sidebar, pages, status bar and notifications."""

import datetime

from PySide6.QtCore import QObject, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMainWindow, QSplitter, QSplitterHandle, QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from app import system
from app import APP_NAME, APP_SUBTITLE, BRAND, __version__
from app.core import appearance
from app.logger import logger
from app.services import scheduler
from app.ui import i18n, theme
from app.ui.glass import Backdrop, GlassFrame, WindowsEffects
from app.ui.i18n import t
from app.ui.pages import backup_pages as bp
from app.ui.pages import docker_pages as dp
from app.ui.pages import oracle_pages as op
from app.ui.pages import system_pages as sp
from app.ui.pages.appearance_page import AppearancePage
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.sql_page import SqlPage
from app.ui.pages.guide_page import GuidePage
from app.ui.pages.start_page import StartPage
from app.ui.pages.wizard import WizardPage
from app.ui.widgets import Toast, combo, confirm, label, run_async
from app.utils import get_resource_dir

# (title, icon, page key, arguments for the page)
NAV = [
    ("Overview", [("Dashboard", "dashboard", "dashboard", {})]),
    ("Oracle Database", [("Connections", "plug", "connections", {}), ("Explorer", "tree", "explorer", {}), ("SQL Workspace", "sql", "sql", {}), ("Users and Schemas", "users", "users", {}),
                         ("Tablespaces", "database", "tablespaces", {}), ("Database Health", "health", "health", {}), ("Khmer and Unicode", "text", "charset", {})]),
    ("Backup and Restore", [("Back Up", "backup", "backup", {}), ("Restore", "restore", "restore", {}), ("Dump Files", "file", "dumps", {}), ("Schema Migration", "migrate", "migration", {}),
                            ("Schedules", "clock", "scheduler", {}), ("Job History", "history", "jobs", {})]),
    ("Docker", [("Containers", "container", "containers", {}), ("Create Container", "add", "create", {}), ("Images", "image", "images", {}), ("Volumes", "volume", "volumes", {}),
                ("Networks", "network", "networks", {}), ("Docker Status", "info", "engine", {})]),
    ("Monitoring", [("Database Monitor", "session", "dbmon", {}), ("Docker Monitor", "chart", "dockermon", {})]),
    ("System", [("Error Diagnostics", "alert", "diagnostics", {}), ("Logs", "log", "logs", {}), ("Notifications", "bell", "notifications", {}), ("Settings", "settings", "settings", {}), ("Appearance", "palette", "appearance", {})]),
    ("Help and Support", [("User Guide", "book", "guide", {}), ("Getting Started", "flag", "start", {}), ("Troubleshooting", "help", "guide", {"topic": "troubleshooting"}),
                          ("Keyboard Shortcuts", "keyboard", "guide", {"topic": "shortcuts"}), ("About", "info", "about", {})]),
]
PAGES = {"dashboard": DashboardPage, "containers": dp.ContainersPage, "create": WizardPage, "images": dp.ImagesPage, "volumes": dp.VolumesPage, "networks": dp.NetworksPage, "engine": dp.EnginePage,
         "connections": op.ConnectionsPage, "explorer": op.ExplorerPage, "users": op.UsersPage, "tablespaces": op.TablespacesPage, "sql": SqlPage, "health": op.HealthPage, "charset": op.CharsetPage,
         "backup": bp.BackupPage, "restore": bp.RestorePage, "dumps": bp.DumpsPage, "migration": bp.MigrationPage, "scheduler": bp.SchedulerPage, "jobs": bp.JobsPage,
         "dockermon": dp.DockerMonitorPage, "dbmon": op.DbMonitorPage, "logs": sp.LogsPage, "diagnostics": sp.DiagnosticsPage, "notifications": sp.NotificationsPage, "settings": sp.SettingsPage, "appearance": AppearancePage, "guide": GuidePage, "start": StartPage, "about": sp.AboutPage}


class JobBridge(QObject):
    """Moves job events from worker threads to the UI thread."""
    event = Signal(object, str)


class _Handle(QSplitterHandle):
    """The gap beside the sidebar can be dragged, but shows nothing."""
    def paintEvent(self, _):
        pass


class _Nav(QTreeWidget):
    def drawBranches(self, *_):
        """No lines, and no selection colour beside the rounded one."""


class _Split(QSplitter):
    def createHandle(self):
        return _Handle(self.orientation(), self)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.notifications, self.unread, self.children_windows = ctx, [], 0, []
        self.pages, self.docker_info, self.oracle_info, self.current = {}, None, None, ("dashboard", {})
        self.help_from = ""
        self.setWindowTitle(f"{APP_NAME} - {APP_SUBTITLE}")
        self.setWindowIcon(QIcon(str(get_resource_dir() / "assets" / "image" / "TUFU-DB-Tools-app.ico")))
        self.resize(1360, 840)
        self.setMinimumSize(1080, 660)
        self.bridge = JobBridge()
        self.bridge.event.connect(self._job_event, Qt.QueuedConnection)
        ctx.jobs.subscribe(lambda job, what: self.bridge.event.emit(job, what) if what != "log" else None)
        keys = {"Ctrl+1": "dashboard", "Ctrl+2": "containers", "Ctrl+3": "connections", "Ctrl+4": "sql", "Ctrl+5": "backup", "Ctrl+6": "restore"}
        for k, page in keys.items():
            QShortcut(QKeySequence(k), self, activated=lambda p=page: self.go(p))
        for k in ("Ctrl+R", "F6"):
            QShortcut(QKeySequence(k), self, activated=self._refresh)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._toggle_side)
        QShortcut(QKeySequence("F1"), self, activated=self.help)
        if system.current.menu_bar:
            self._menu_bar()
        self._build()

    # ---- layout
    def _build(self):
        """Runs once. Changes of the look or language are applied to these same widgets, so sessions, jobs and forms are kept."""
        s = self.ctx.settings
        self.native = ""
        theme.manager.apply(s["appearance"], s["performance"])
        i18n.set_language(s["language"])
        root = self.root = Backdrop()
        v = QVBoxLayout(root)
        header, bar = self._header(), self._status()
        v.addWidget(header)
        self.split = _Split()
        self.side = self._sidebar()
        self.stack = QStackedWidget()
        self.split.addWidget(self.side), self.split.addWidget(self.stack)
        self.split.setCollapsible(0, False), self.split.setCollapsible(1, False)
        self.split.setStretchFactor(1, 1)
        v.addWidget(self.split, 1)
        v.addWidget(bar)
        self.setCentralWidget(root)
        for w in (header, self.side, bar):
            theme.dress(w)

        def look():
            glass = theme.T["glass"]
            v.setContentsMargins(*((12, 12, 12, 8) if glass else (0, 0, 0, 0)))
            v.setSpacing(8 if glass else 0)
            self.split.setHandleWidth(8 if glass else 3)
            self._apply_side()
        theme.bind(root, look)
        theme.manager.changed.connect(self._native)
        self.go(self.current[0], **self.current[1])

    def _menu_bar(self):
        """macOS: the menu at the top of the screen. Qt moves About, Settings and Quit to the menu of the application."""
        bar = self.menuBar()
        for name, entries in (("File", (("New connection", "Ctrl+N", lambda: self.go("connections")), ("Settings…", "Ctrl+,", lambda: self.go("settings")), ("Close", "Ctrl+W", self.close), ("Quit TUFU DB Tools", "Ctrl+Q", self.close))),
                              ("View", (("Refresh", "", self._refresh), ("Show or hide the sidebar", "", self._toggle_side), ("Dark or light", "", self._toggle_theme))),
                              ("Window", (("Minimize", "Ctrl+M", self.showMinimized), ("Zoom", "", lambda: self.showNormal() if self.isMaximized() else self.showMaximized()))),
                              ("Help", (("User Guide", "Ctrl+?", self.help), ("Getting Started", "", lambda: self.go("start")), ("About TUFU DB Tools", "", lambda: self.go("about"))))):
            m = bar.addMenu(t(name))
            for text, keys, fn in entries:
                a = m.addAction(t(text))
                a.triggered.connect(lambda _=False, fn=fn: fn())
                a.setShortcut(QKeySequence(keys))
                a.setMenuRole({"Settings…": QAction.PreferencesRole, "About TUFU DB Tools": QAction.AboutRole, "Quit TUFU DB Tools": QAction.QuitRole}.get(text, QAction.NoRole))

    def help(self):
        """The guide for the page that is open. F1 in the guide itself goes back to that page."""
        if self.current[0] != "guide":
            self.help_from = self.current[0]
            self.go("guide", context=self.help_from)
        elif self.help_from:
            self.go(self.help_from)

    def first_start(self):
        """The welcome page, once, and never for somebody who already works with the program."""
        s = self.ctx.settings
        if s["onboarding"] is None:
            known = bool(self.ctx.config.imported_from or self.ctx.store.jobs(1) or any(p.get("password") for p in self.ctx.config.get_all_profiles().values()))
            s.set("onboarding", {"query": False})
            if not known:
                self.go("start")

    def _tool(self, icon_name, tip, fn):
        b = QToolButton()
        theme.bind(b, lambda: b.setIcon(theme.icon(icon_name)))
        b.setIconSize(QSize(19, 19))
        b.setToolTip(t(tip))
        b.setAccessibleName(tip)
        b.clicked.connect(lambda *_: fn())
        return b

    def _header(self):
        f = GlassFrame()
        f.setObjectName("header")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 9, 16, 9)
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
        self.environment = label("")
        self.environment.setObjectName("badge")
        self.profile = combo([])
        self.profile.setMinimumWidth(230)
        self.profile.setToolTip("Active database connection")
        self.profile.currentTextChanged.connect(self._profile_changed)
        h.addWidget(self.environment)
        h.addWidget(self.profile)
        self.h_docker = QToolButton()
        self.h_docker.setText("●  Docker")
        self.h_docker.setToolTip("Checking Docker…")
        self.h_docker.clicked.connect(lambda *_: self.go("engine"))
        h.addWidget(self.h_docker)
        self.bell = self._tool("bell", "Notifications", lambda: self.go("notifications"))
        self.bell.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        h.addWidget(self.bell)
        h.addWidget(self._tool("sun", "Switch between dark and light", self._toggle_theme))
        h.addWidget(self._tool("palette", "Appearance", lambda: self.go("appearance")))
        h.addWidget(self._tool("settings", "Settings", lambda: self.go("settings")))
        h.addWidget(self._tool("help", "Guide for this page (F1)", self.help))
        self.reload_profiles()
        self.mark_read(False)
        return f

    def _sidebar(self):
        f = GlassFrame()
        f.setObjectName("sidebar")
        v = QVBoxLayout(f)
        v.setContentsMargins(8, 12, 8, 8)
        self.nav = _Nav()
        self.nav.setObjectName("nav")
        self.nav.setHeaderHidden(True)
        self.nav.setRootIsDecorated(False)
        self.nav.setItemsExpandable(False)
        self.nav.setIndentation(0)
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_groups, self.nav_pages = [], []
        for group, items in NAV:
            parent = self.nav
            if group:
                parent = QTreeWidgetItem(self.nav, [t(group)])
                parent.setFlags(Qt.ItemIsEnabled)
                font = parent.font(0)
                font.setBold(True)
                font.setPixelSize(12)
                parent.setFont(0, font)
                parent.setData(0, Qt.UserRole + 1, t(group))
                parent.setExpanded(True)
                self.nav_groups.append(parent)
            for title, ic, key, args in items:
                it = QTreeWidgetItem(parent, [t(title)])
                it.setData(0, Qt.UserRole + 2, ic)
                it.setToolTip(0, t(title))
                it.setData(0, Qt.UserRole, (key, args))
                it.setData(0, Qt.UserRole + 1, t(title))
                self.nav_pages.append(it)
        theme.bind(self.nav, lambda: self.nav.setPalette(theme.plain_selection()))
        theme.bind(self.nav, lambda: [it.setIcon(0, theme.nav_icon(it.data(0, Qt.UserRole + 2))) for it in self.nav_pages])
        self.nav.itemClicked.connect(self._nav_clicked)
        self.nav.itemActivated.connect(self._nav_clicked)
        v.addWidget(self.nav, 1)
        return f

    def _status(self):
        f = GlassFrame()
        f.setObjectName("statusbar")
        f.shadow = False
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 5, 14, 5)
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
        for g in self.nav_groups:
            g.setText(0, "" if small else g.data(0, Qt.UserRole + 1))
            g.setSizeHint(0, QSize(10, 10) if small else QSize())
        for it in self.nav_pages:
            it.setText(0, "" if small else it.data(0, Qt.UserRole + 1))
        for g in self.nav_groups:   # everything is always visible: no folding
            g.setExpanded(True)
        width, was = 62 if small else self.ctx.settings["appearance"]["sidebar_width"], self.side.width()
        if getattr(self, "_side_width", None) == width:
            return          # keep the width the user dragged it to
        self._side_width = width

        def end():
            self.side.setMinimumWidth(62 if small else 200)
            self.side.setMaximumWidth(62 if small else 380)
            self.split.setSizes([width, max(400, self.width() - width)])
        if not (theme.manager.animated and self.isVisible()):
            return end()
        self.side.setMinimumWidth(40)
        a = self._slide = QPropertyAnimation(self.side, b"maximumWidth", self)
        a.setDuration(160), a.setStartValue(was), a.setEndValue(width)
        a.finished.connect(end)
        a.start()

    def _toggle_theme(self):
        self.set_look(color_mode="light" if theme.manager.dark else "dark")

    def set_look(self, save=True, **changes):
        """Change the look now. Open sessions, running jobs, forms and pages stay as they are."""
        prefs = {**theme.manager.prefs, **changes}
        if save:
            self.ctx.settings.set("appearance", appearance.clean(prefs))
        theme.manager.apply(prefs, self.ctx.settings["performance"])

    def _native(self):
        self.native = WindowsEffects.apply(self)

    def showEvent(self, e):
        super().showEvent(e)
        self._native()

    def set_language(self, code):
        """Translate the widgets that exist. Pages opened later are created in the new language."""
        self.ctx.settings.set("language", code)
        if code == i18n.LANG:
            return
        english = {km: en for en, km in i18n.KM.items()}
        names = [(it, english.get(it.data(0, Qt.UserRole + 1), it.data(0, Qt.UserRole + 1))) for it in self.nav_groups + self.nav_pages]
        i18n.switch(code, QApplication.instance().allWidgets())
        for it, en in names:
            it.setData(0, Qt.UserRole + 1, t(en)), it.setToolTip(0, t(en))
        self._side_width = None
        self._apply_side()
        self._jobs_text()
        self.stack.currentWidget().update()

    # ---- navigation
    def _nav_clicked(self, it, _=0):
        d = it.data(0, Qt.UserRole)
        if d:
            self.go(d[0], **d[1])

    def go(self, key, **args):
        """Open a page. It is created the first time it is needed."""
        if key not in self.pages:
            self.pages[key] = PAGES[key](self.ctx, self)
            self.stack.addWidget(self.pages[key])
            if i18n.LANG != "en":
                i18n.switch(i18n.LANG, [self.pages[key], *self.pages[key].findChildren(QWidget)])
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.current = (key, {k: v for k, v in args.items() if k == "tab"})
        same = [it for it in self.nav_pages if it.data(0, Qt.UserRole)[0] == key]
        best = next((it for it in same if it.data(0, Qt.UserRole)[1] == args), same[0] if same else None)
        if best:
            self.nav.setCurrentItem(best)
            self.nav.scrollToItem(best)
        page.on_show(**args)

    def check_schedules(self):
        """An update, a moved EXE or a removed installation can leave a schedule that Windows no longer starts."""
        wanted = [s for s in self.ctx.store.schedules() if s["enabled"]]
        if wanted:
            def look():
                tasks = scheduler.os_tasks()
                return [s["name"] for s in wanted if scheduler.task_state(s, tasks.get(s["id"])) != "ok"]
            run_async(self, look, self._schedules_checked, lambda e: None)     # the Schedules page shows "Unknown"

    def _schedules_checked(self, names):
        if names:
            self.notify(f"Windows will not start: {', '.join(names)}. Open Schedules and press Repair Windows task.", "warning")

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
        theme.tint(self.profile, "error" if prod else "", "border: 2px solid {};")
        env = self.ctx.profile().get("environment") or "Local"
        self.environment.setText(("⚠ " if prod else "") + (env.upper() if prod else env))
        self.environment.setToolTip("Environment of the active connection")
        theme.tint(self.environment, {"Production": "error", "UAT": "warning", "Testing": "accent", "Development": "ok"}.get(env, "muted"), "color: {0}; border-color: {0};")
        self.profile.setToolTip("PRODUCTION database" if prod else "Active database connection")

    def _profile_changed(self, name):
        if name and name != self.ctx.active_name:
            self.ctx.profiles.switch_profile(name)
            self.reload_profiles()
            self.s_oracle.setText("Oracle: checking…")
            theme.tint(self.s_oracle)
            page = self.stack.currentWidget()
            if self.current[0] not in ("sql", "create", "settings"):
                page.on_show()

    def set_docker_status(self, e):
        if not e:
            return
        self.docker_info = e
        up = e["running"]
        self.s_docker.setToolTip(f"Version {e['version']}" if up else e["error"])
        self.s_docker.setText(f"●  Docker {'running' if up else 'not running'}")
        theme.tint(self.s_docker, "ok" if up else "error")
        self.h_docker.setToolTip(self.s_docker.text()[3:] + ". Click for details.")
        theme.tint(self.h_docker, "ok" if up else "error")

    def set_oracle_status(self, info, error=""):
        self.oracle_info = (info, error)
        self.s_oracle.setText(f"●  {self.ctx.active_name}: {(info['open_mode'] or 'connected').lower()}" if info else f"●  {self.ctx.active_name or 'Oracle'}: not connected")
        theme.tint(self.s_oracle, "ok" if info else "warning")
        self.s_oracle.setToolTip(error)

    def _jobs_text(self):
        a = self.ctx.jobs.active()
        self.s_jobs.setText(f"{t('Active jobs')}: {len(a)} · {a[0].name}: {a[0].operation}"[:130] if a else "")

    def _job_event(self, job, what):
        self._jobs_text()
        if what == "done":
            kind = {"Completed": "success", "Completed with warnings": "warning", "Cancelled": "warning"}.get(job.state, "error")
            self.notify(f"{job.name}: {job.state}" + (f"\n{job.error}" if job.error else ""), kind)
            if not self.isActiveWindow():
                QApplication.alert(self, 0)

    def notify(self, text, kind="info"):
        text = system.words(logger.scrub(text))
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
