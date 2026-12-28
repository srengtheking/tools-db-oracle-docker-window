"""Connections, explorer, users, tablespaces, health, monitoring and character sets."""

import json
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QListWidget, QSpinBox, QSplitter, QTabWidget,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from app import system
from app.docker_manager import DockerManager
from app.services import export
from app.services import oracle_service as ora
from app.ui.theme import bind, icon, status_key, tint
from app.ui.widgets import (Card, DataTable, Dialog, LogView, Page, PasswordEdit, PathEdit, ask_text, button, combo, confirm, confirm_sql,
                            confirm_typed, form, label, row, with_actions, EmptyState, Section, show_error, show_info, text_dialog, toast)
from app.utils import format_bytes

date = lambda v: v.strftime("%Y-%m-%d %H:%M") if v else ""
ENVIRONMENTS = ["Local", "Development", "Testing", "UAT", "Production"]


class ConnectionsPage(Page):
    title, subtitle = "Connections", "Passwords are kept in Windows Credential Manager"

    def build(self):
        self.action("Import…", self._import)
        self.action("Export…", self._export)
        self.action("New connection", lambda: self._new(), "primary", "add")
        split = QSplitter()
        self.table = DataTable([("Connection", "name"), ("In use", "active")],
                               empty="No connections.", fit=True)
        self.table.selected.connect(self._selected)
        self.table.activated.connect(lambda r: self._activate())
        split.addWidget(self.table)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(14)
        c = Card()
        self.f_name, self.host, self.service, self.user, self.pwd = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit(), PasswordEdit()
        self.port, self.timeout = QSpinBox(), QSpinBox()
        self.port.setRange(1, 65535), self.timeout.setRange(2, 120), self.timeout.setSuffix(" s")
        self.by, self.role, self.env = combo([("Service name", "SERVICE"), ("SID", "SID")]), combo([("Normal", ""), "SYSDBA"]), combo(ENVIRONMENTS)
        self.ver = combo([("Detect", ""), "11g", "12c", "18c", "19c", "21c", "23ai"])
        self.ro = QCheckBox("Read-only: this app cannot change data")
        self.ro.setToolTip("Protects against mistakes made in this application. It is not a security boundary: for real protection, connect with a database account that can only read.")
        c.add(form(("Name", self.f_name), ("Host", self.host), ("Port", self.port), ("Service name or SID", self.service),
                   ("Username", self.user), ("Password", self.pwd), ("Environment", self.env), ("", self.ro)))
        self.env.currentTextChanged.connect(lambda e: self.ro.setChecked(True) if e == "Production" else None)
        v.addWidget(c)
        d = Section("Docker container and dump folder", "Needed for backup and restore")
        self.container = combo([])
        self.container.setEditable(True)
        self.win_dump, self.ctr_dump = PathEdit(), QLineEdit()
        d.add(form(("Container", self.container), ("Windows dump folder", self.win_dump), ("Folder in the container", self.ctr_dump)))
        d.add(row(button("Detect folder", self._detect, tip="Reads the folder mapping of the container and tests it")))
        d.add(label("Leave the folders empty to detect them automatically.", "muted", True))
        v.addWidget(d)
        a = Section("More options", "Encryption, Oracle version, SID, SYSDBA, timeout")
        self.tls, self.wallet = QCheckBox("Encrypted connection (TLS)"), PathEdit()
        self.tls.setToolTip("Needs a TCPS port on the server, often 2484. The certificate and the name of the server are checked.")
        self.wallet.setToolTip("Folder with ewallet.pem. Leave it empty when Windows already trusts the server's certificate.")
        a.add(self.tls)
        a.add(form(("Oracle version", self.ver), ("Connect by", self.by), ("Role", self.role), ("Timeout", self.timeout), ("Certificate folder", self.wallet)))
        v.addWidget(a)
        v.addStretch(1)
        self.result = label("", "", True)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        right = with_actions(inner, button("Save", self._save, "primary"), button("Test connection", self._test, icon_name="plug"),
                             button("Use this connection", self._activate, tip="Make this the active connection"))
        self.table.more(button("Duplicate", self._dup), button("Delete…", self._delete, "danger"))
        right.layout().setContentsMargins(12, 0, 0, 0)
        right.layout().insertWidget(1, self.result)
        split.addWidget(right)
        split.setSizes([320, 810])
        self.add(split, 1)
        self.original = ""

    def on_show(self, new=None, name="", password=False, **kw):
        self.refresh()
        if password:
            self._select(self.ctx.active_name)
            self.pwd.setFocus()
            tint(self.result)
            self.result.setText("Enter the password, then press Save.")
        self.run(lambda: [c["name"] for c in self.ctx.docker.containers() if c["oracle"]], self._containers, lambda e: None)
        if new:
            self._new(name, new)

    def _containers(self, names):
        text = self.container.currentText()
        self.container.clear()
        self.container.addItems([""] + names)
        self.container.setCurrentText(text)

    def refresh(self):
        rows = []
        for n, p in self.ctx.config.get_all_profiles().items():
            rows.append({"name": n, "environment": p.get("environment", "Local"), "oracle_version": p.get("oracle_version", ""), "active": "●" if n == self.ctx.active_name else "",
                         "address": f"{p.get('host') or 'localhost'}:{p.get('port')}/{p.get('service')}"})
        self.table.set_rows(rows)
        if not self.table.current():
            self._select(self.ctx.active_name)

    def _select(self, name):
        for i in range(self.table.table.rowCount()):
            if self.table._row_data(i)["name"] == name:
                self.table.table.selectRow(i)

    def _selected(self):
        r = self.table.current()
        if r:
            self._fill(r["name"], self.ctx.config.get_profile(r["name"]) or {})

    def _fill(self, name, p):
        self.original = name if name in self.ctx.config.get_all_profiles() else ""
        self.f_name.setText(name), self.host.setText(p.get("host") or "localhost"), self.port.setValue(int(p.get("port") or 1521))
        self.env.setCurrentText(p.get("environment", "Local"))
        self.service.setText(p.get("service", "")), self.by.setCurrentIndex(max(0, self.by.findData(p.get("connect_by", "SERVICE"))))
        self.user.setText(p.get("username", "")), self.pwd.setText(p.get("password", "")), self.role.setCurrentIndex(1 if p.get("role") == "SYSDBA" else 0)
        self.ver.setCurrentIndex(max(0, self.ver.findText(p.get("oracle_version") or "Detect"))), self.timeout.setValue(int(p.get("timeout") or 10))
        self.ro.setChecked(bool(p.get("read_only", p.get("environment") == "Production")))
        self.container.setCurrentText(p.get("container", "")), self.win_dump.setText(p.get("windows_dump_path", "")), self.ctr_dump.setText(p.get("container_dump_path", ""))
        self.tls.setChecked(ora.is_tls(p)), self.wallet.setText(p.get("wallet", ""))
        self.result.setText("")

    def _data(self):
        old = self.ctx.config.get_profile(self.original) or {}
        return {**old, "host": self.host.text().strip() or "localhost", "port": self.port.value(), "service": self.service.text().strip(), "connect_by": self.by.currentData(),
                "username": self.user.text().strip(), "password": self.pwd.text(), "role": self.role.currentData() or "", "environment": self.env.currentText(),
                "oracle_version": self.ver.currentData() or "", "timeout": self.timeout.value(), "protocol": "TCPS" if self.tls.isChecked() else "", "wallet": self.wallet.text().strip(), "read_only": self.ro.isChecked(), "container": self.container.currentText().strip(),
                "windows_dump_path": self.win_dump.text(), "container_dump_path": self.ctr_dump.text().strip(), "docker_path": old.get("docker_path", "docker"),
                "last_backup": old.get("last_backup", ""), "last_restore": old.get("last_restore", "")}

    def _save(self):
        name, data = self.f_name.text().strip(), self._data()
        names = self.ctx.config.get_all_profiles()
        if name != self.original and name in names:
            return show_error(self, f"A connection named '{name}' already exists.")
        was_active = self.original == self.ctx.active_name
        ok, msg = self.ctx.profiles.save_profile(name, data)
        if not ok:
            return show_error(self, msg)
        if self.original and self.original != name:
            self.ctx.config.delete_profile(self.original)
            if was_active:
                self.ctx.profiles.switch_profile(name)
        self.original = name
        self.win.reload_profiles()
        self.refresh()
        if name in self.ctx.config.unsaved_passwords:
            return toast(self, "Saved, but Windows did not accept the password. It is kept only until you close the application.", "warning")
        toast(self, "Connection saved.", "success")
        return True

    def _new(self, name="", data=None):
        self.table.table.clearSelection()
        self._fill(name or "New connection", data or {"environment": "Local", "username": "system", "service": "ORCLPDB1", "port": 1521})
        self.original = ""
        self.f_name.setFocus()

    def _dup(self):
        data, name = self._data(), self.f_name.text().strip() + " copy"
        data.update(last_backup="", last_restore="")
        self.original = ""
        self.f_name.setText(name)
        toast(self, "Change the copy, then press Save.")

    def _delete(self):
        if self.original and confirm(self, "Delete connection?", f"'{self.original}' and its saved password are removed. The database is not changed.", "Delete", True):
            ok, msg = self.ctx.profiles.delete_profile(self.original)
            if not ok:
                return show_error(self, msg)
            self.original = ""
            self.win.reload_profiles()
            self.refresh()

    def _activate(self):
        if self.original:
            self.ctx.profiles.switch_profile(self.original)
            self.win.reload_profiles()
            self.refresh()
            self._login(ora.check)       # switching is not a request to repeat a refused password

    def _test(self):
        self._login(ora.test)

    def _login(self, how):
        data = self._data()
        again = how is ora.test and ora.was_refused(data)
        self.result.setText("The database refused this login before. Trying it once more. Several wrong passwords can lock the account." if again else "Connecting…")
        tint(self.result)

        def ok(i):
            tint(self.result, "ok")
            self.result.setText(f"Connected. Oracle {i['version']} · {i['container'] or i['name']} · {i['open_mode']} · {i['charset']}")

        def fail(e):
            tint(self.result, "error")
            self.result.setText(str(e))
        self.run(lambda: how(data), ok, fail)

    def _detect(self):
        name, folder = self.container.currentText().strip(), self.win_dump.text()

        def ok(r):
            good, info, msg = r
            if good:
                self.win_dump.setText(info["windows_path"]), self.ctr_dump.setText(info["container_path"])
                toast(self, msg + " Press Save to keep it.", "success")
            else:
                show_error(self, msg, "No usable folder mapping")
        self.run(lambda: self.ctx.docker.resolve_dump_mount(name, folder), ok)

    def _export(self):
        p = QFileDialog.getSaveFileName(self, "Export connections", "tufu-connections.json", "JSON (*.json)")[0]
        if p:
            data = {n: {k: v for k, v in d.items() if k != "password"} for n, d in self.ctx.config.get_all_profiles().items()}
            self.guard(Path(p).write_text, json.dumps({"profiles": data}, indent=2, ensure_ascii=False), "utf-8")
            toast(self, "Connections exported without passwords.", "success")

    def _import(self):
        p = QFileDialog.getOpenFileName(self, "Import connections", "", "JSON (*.json)")[0]
        if not p:
            return

        def go():
            data = json.loads(Path(p).read_text(encoding="utf-8-sig")).get("profiles")
            if not isinstance(data, dict):
                raise ValueError("This file does not contain connections.")
            n = 0
            for name, d in data.items():
                if isinstance(d, dict) and self.ctx.profiles.validate_profile_data({k: v for k, v in d.items()})[0]:
                    self.ctx.register_profile(str(name), {"password": "", "docker_path": "docker", "last_backup": "", "last_restore": "",
                                                          "windows_dump_path": "", "container_dump_path": "", "container": "", **d})
                    n += 1
            self.win.reload_profiles(), self.refresh()
            toast(self, f"{n} connection(s) imported.", "success")
        self.guard(go)


class OraclePage(Page):
    """Page that reads from the active connection."""
    def on_show(self, **kw):
        self.refresh()

    def db(self, fn, ok, fail=None):
        prof = self.ctx.profile()

        def work():
            with ora.session(prof, 120) as s:
                return fn(s)
        self.run(work, lambda r: (self.fine(), ok(r)), fail or (lambda e: self.problem(e)))

    ready = None       # the connection this page has already read from
    is_blocked = False

    def problem(self, e):
        name, text = self.ctx.active_name, str(e).splitlines()[0]
        if self.ready == name:   # keep what is on screen: only this one request failed
            self.sub.setText(f"{name}: {text}")
            tint(self.sub, "error")
            return
        if not hasattr(self, "blocked"):
            self.blocked = EmptyState("plug")
            self.blocked.buttons.addWidget(button("Open connection", lambda: self.win.go("connections", password=not self.ctx.profile().get("password")), "primary", "plug"))
            self.blocked.buttons.addWidget(button("Try again", self.refresh, icon_name="refresh"))
            self.layout().addWidget(self.blocked, 1)
        no_password = not self.ctx.profile().get("password")
        self.blocked.show_("Enter your password to continue" if no_password else "Not connected to the database",
                           f"No password is saved for '{name}'. It is kept in {system.words('Windows Credential Manager')}, so you enter it only once." if no_password else f"{name}: {text}")
        self._block(True)

    def _block(self, on):
        if on != self.is_blocked:
            self.is_blocked = on
            self.blocked.setVisible(on), self.content.setVisible(not on), self.actions_box.setVisible(not on)
            self.sub.setVisible(not on)

    def fine(self):
        self.ready = self.ctx.active_name
        self._block(False)
        tint(self.sub)
        self.sub.setText(f"{self.subtitle} · {self.ctx.active_name}")

    def change(self, title, statements, danger=False, done="Done."):
        """Preview, confirm, run and refresh."""
        if self.allow_change(title) and confirm_sql(self, title, statements, danger):
            prof = self.ctx.profile()
            self.run(lambda: ora.execute_all(prof, statements), lambda _: (toast(self, done, "success"), self.refresh()),
                     lambda e: (show_error(self, str(e)), self.refresh()))


class ExplorerPage(OraclePage):
    title, subtitle = "Explorer", "Read-only browsing of schemas and objects"
    LEAF = ["TABLE", "VIEW", "MATERIALIZED VIEW"]

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.system = QCheckBox("Oracle's own schemas")
        self.system.toggled.connect(lambda _: self.refresh())
        self.actions.insertWidget(0, self.system)
        split = QSplitter()
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 0, 0)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Filter loaded names")
        self.find.textChanged.connect(self._filter)
        v.addWidget(self.find)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemExpanded.connect(self._expand)
        self.tree.currentItemChanged.connect(lambda it, _: self._open(it))
        v.addWidget(self.tree, 1)
        split.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)
        self.what = label("Select an object", "heading")
        rv.addLayout(row(self.what, None, button("Generate SELECT", self._select, icon_name="sql"), button("Export data…", self._export, icon_name="file"), button("Copy name", self._copy), stretch=False))
        self.tabs = QTabWidget()
        self.cols = DataTable([("#", "column_id"), ("Column", "column_name"), ("Type", "data_type"), ("Null", "nullable"), ("Comment", "comments")], search=False, empty="No columns.")
        self.cons = DataTable([("Constraint", "constraint_name"), ("Kind", "kind"), ("Columns", "columns"), ("Refers to", "refers_to"), ("Status", "status")], search=False, empty="No constraints.")
        data = QWidget()
        dv = QVBoxLayout(data)
        dv.setContentsMargins(0, 0, 0, 0)
        self.grid_box, self.grid, self.page = dv, None, 0
        self.pager = label("", "muted")
        self.prev, self.nxt = button("Previous", lambda: self._data(self.page - 1)), button("Next", lambda: self._data(self.page + 1))
        dv.addLayout(row(self.prev, self.nxt, self.pager))
        self.ddl = LogView(100000)
        for w, n in ((self.cols, "Columns"), (self.cons, "Constraints"), (data, "Data"), (self.ddl, "DDL")):
            self.tabs.addTab(w, n)
        self.tabs.currentChanged.connect(lambda _: self._tab())
        rv.addWidget(self.tabs, 1)
        split.addWidget(right)
        split.setSizes([330, 800])
        self.add(split, 1)
        self.obj, self.loaded = None, set()
        bind(self.tree, self._icons)

    def on_show(self, **kw):
        if self.is_blocked or self.tree.topLevelItemCount() == 0 or getattr(self, "seen", "") != self.ctx.active_name:
            self.refresh()

    def _icons(self):
        walk = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while walk:
            it = walk.pop()
            walk += [it.child(i) for i in range(it.childCount())]
            if it.data(0, Qt.UserRole + 5):
                it.setIcon(0, icon(it.data(0, Qt.UserRole + 5)))

    def _node(self, parent, text, data, icon_name, children=True):
        it = QTreeWidgetItem(parent, [text])
        it.setData(0, Qt.UserRole, data)
        it.setData(0, Qt.UserRole + 5, icon_name)
        it.setIcon(0, icon(icon_name))
        if children:
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return it

    def refresh(self):
        self.seen, system = self.ctx.active_name, self.system.isChecked()

        def show(r):
            self.fine()
            self.tree.clear()
            info, pdbs, users = r
            root = self._node(self.tree, f"{info['name']} · {info['container'] or 'database'} · Oracle {info['version']}", None, "database")
            if pdbs:
                box = self._node(root, "Pluggable databases", None, "container")
                for p in pdbs:
                    self._node(box, f"{p['name']} ({p['open_mode']})", None, "database", False)
            box = self._node(root, f"Schemas ({len(users)})", None, "users")
            for u in users:
                self._node(box, u["username"], ("schema", u["username"]), "users")
            root.setExpanded(True), box.setExpanded(True)
        self.db(lambda s: (ora.database_info(s), s.optional("SELECT name, open_mode FROM v$pdbs ORDER BY con_id") or [], ora.schemas(s, system)), show)

    def _expand(self, it):
        d = it.data(0, Qt.UserRole)
        if not d or it.childCount():
            return
        if d[0] == "schema":
            def show(counts):
                for k in ora.OBJECT_TYPES:
                    if counts.get(k):
                        self._node(it, f"{k.title()}s ({counts[k]})" if not k.endswith("X") else f"Indexes ({counts[k]})", ("kind", d[1], k), "folder")
                if not it.childCount():
                    self._node(it, "Empty schema", None, "info", False)
            self.db(lambda s: ora.object_counts(s, d[1]), show)
        elif d[0] == "kind":
            def fill(rows):
                for r in rows:
                    n = self._node(it, r["object_name"] + ("" if r["status"] == "VALID" else "  (invalid)"), ("object", d[1], d[2], r["object_name"]), "file", False)
                    if r["status"] != "VALID":
                        n.setForeground(0, Qt.red)
                if len(rows) >= 5000:
                    self._node(it, "Only the first 5000 are shown", None, "info", False)
                self._filter(self.find.text())
            self.db(lambda s: ora.objects(s, d[1], d[2]), fill)

    def _filter(self, text):
        text = text.lower()

        def walk(it):
            d = it.data(0, Qt.UserRole)
            if d and d[0] == "object":
                it.setHidden(bool(text) and text not in it.text(0).lower())
            for i in range(it.childCount()):
                walk(it.child(i))
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def _open(self, it):
        d = it.data(0, Qt.UserRole) if it else None
        if d and d[0] == "object":
            self.obj, self.page, self.loaded = d[1:], 0, set()
            self.what.setText(f"{d[1]}.{d[3]}")
            for i in range(3):
                self.tabs.setTabEnabled(i, d[2] in self.LEAF)
            if d[2] not in self.LEAF:
                self.tabs.setCurrentIndex(3)
            self._tab()

    def _tab(self):
        i = self.tabs.currentIndex()
        if not self.obj or i in self.loaded:
            return
        self.loaded.add(i)
        obj = owner, kind, name = self.obj
        mine = lambda fn: (lambda r: fn(r) if self.obj == obj else None)   # ignore answers for an object that was left
        if i == 0:
            self.db(lambda s: ora.columns(s, owner, name), mine(self.cols.set_rows))
        elif i == 1:
            self.db(lambda s: ora.constraints(s, owner, name), mine(self.cons.set_rows))
        elif i == 2:
            self._data(0)
        else:
            self.ddl.setPlainText("Loading…")
            self.db(lambda s: ora.ddl(s, owner, kind, name), mine(self.ddl.setPlainText), lambda e: self.ddl.setPlainText(str(e)))

    def _data(self, page):
        size, obj = int(self.ctx.settings["page_size"]), self.obj

        def show(r):
            if self.obj != obj:
                return
            cols, rows = r
            self.page = page
            if self.grid:
                self.grid.deleteLater()
            self.grid = DataTable([(c, i) for i, c in enumerate(cols)], search=False, empty="No rows.")
            self.grid.set_rows([dict(enumerate(x)) for x in rows])
            self.grid_box.insertWidget(0, self.grid, 1)
            self.pager.setText(f"Rows {page * size + 1} to {page * size + len(rows)}" if rows else "No rows")
            self.prev.setEnabled(page > 0), self.nxt.setEnabled(len(rows) == size)
        self.db(lambda s: ora.table_page(s, obj[0], obj[2], page, size), show)

    def _name(self):
        from app.security.validate import _IDENT
        return ".".join(x if _IDENT.match(x) and x == x.upper() else ora.quoted(x) for x in (self.obj[0], self.obj[2])) if self.obj else ""

    def _copy(self):
        if self.obj:
            QApplication.clipboard().setText(self._name())
            toast(self, "Name copied.")

    def _select(self):
        if self.obj and self.obj[1] in self.LEAF:
            cols = [r["column_name"] for r in self.cols.data]
            self.win.go("sql", text="SELECT " + (",\n       ".join(cols) or "*") + f"\nFROM {self._name()};\n")

    def _export(self):
        if not self.obj or self.obj[1] not in self.LEAF:
            return toast(self, "Select a table or view first.", "warning")
        p = QFileDialog.getSaveFileName(self, "Export data", f"{self.obj[2]}.csv", "CSV, UTF-8 (*.csv);;Excel (*.xlsx)")[0]
        if not p:
            return
        prof, (owner, _, name) = self.ctx.profile(), self.obj

        def work(j):
            j.status(f"Exporting {owner}.{name}")
            with ora.session(prof, 3600) as s, s.con.cursor() as cur:
                cur.arraysize = 1000
                cur.execute(f"SELECT * FROM {ora.quoted(owner)}.{ora.quoted(name)}")
                n = 0

                def rows():
                    nonlocal n
                    for r in cur:
                        if n % 5000 == 0:
                            j.check_cancel()
                            j.status(f"Exporting {owner}.{name}: {n} rows")
                        n += 1
                        if p.endswith(".xlsx") and n > 1_048_575:
                            raise ValueError("Excel files hold at most 1,048,575 rows. Export to CSV instead.")
                        yield [ora.show(v) for v in r]
                (export.to_xlsx if p.endswith(".xlsx") else export.to_csv)(p, [d[0] for d in cur.description], rows())
            j.log(f"{n} rows saved to {p}")
        self.ctx.jobs.submit(f"Export {owner}.{name}", "data export", work, heavy=False)
        toast(self, "Export started. See Job History for progress.")


class UsersPage(OraclePage):
    title, subtitle = "Users and Schemas", "Every change shows its SQL before it runs"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("New user", self._new, "primary", "add")
        self.table = DataTable([("User", "username"), ("Status", "account_status"), ("Size", "size", format_bytes), ("Default tablespace", "default_tablespace"),
                                ("Temporary", "temporary_tablespace"), ("Created", "created", date), ("Password expires", "expiry_date", date), ("Profile", "profile")],
                               status_keys=["account_status"], empty="No users.")
        self.table.selected.connect(self._privs)
        self.sys = QCheckBox("Oracle's own users")
        self.sys.toggled.connect(lambda _: self._fill())
        self.table.bar.insertWidget(1, self.sys)
        self.priv = DataTable([("Kind", "kind"), ("Privilege", "privilege"), ("Can pass on", "admin_option")], empty="Select a user to see its privileges.")
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.table), split.addWidget(self.priv)
        split.setSizes([400, 220])
        own = lambda r: r["oracle_maintained"] != "Y"
        pwd, grant = button("Change password…", self._password), button("Grant…", self._grant)
        lock, unlock = button("Lock", lambda: self._lock(True)), button("Unlock", lambda: self._lock(False))
        space, drop = button("Quota…", self._space), button("Drop user…", self._drop, "danger")
        self.table.tools(pwd, grant, lock, unlock, space, drop)
        self.table.needs(pwd), self.table.needs(grant, space, drop, when=own)
        self.table.needs(lock, when=lambda r: own(r) and "LOCKED" not in r["account_status"]), self.table.needs(unlock, when=lambda r: "LOCKED" in r["account_status"])
        revoke = button("Revoke…", self._revoke)
        self.priv.bar.insertWidget(0, label("Privileges", "heading"))
        self.priv.tools(revoke), self.priv.needs(revoke)
        self.add(split, 1)
        self.rows, self.ts = [], []

    def refresh(self):
        def show(r):
            self.fine()
            self.rows, self.ts, self.where = r
            self._fill()
        self.db(lambda s: (ora.users(s), [(t["name"], t["contents"]) for t in ora.tablespaces(s)], s.value("SELECT SYS_CONTEXT('USERENV','CON_NAME') FROM dual")), show)

    def _fill(self):
        self.table.set_rows([r for r in self.rows if self.sys.isChecked() or r["oracle_maintained"] == "N"])

    def _privs(self):
        r = self.table.current()
        if r:
            self.db(lambda s: ora.user_privileges(s, r["username"]), self.priv.set_rows)

    def _user(self, system_ok=False):
        r = self.need(self.table, "a user")
        if r and r["oracle_maintained"] == "Y" and not system_ok:
            show_error(self, "This user belongs to Oracle and cannot be changed here.")
            return None
        return r

    def _new(self):
        if getattr(self, "where", "") == "CDB$ROOT" and not confirm(self, "You are in the root container", "Normal users belong in a pluggable database. In CDB$ROOT the name must "
                                                                    "start with C##. Connect to the PDB (for example ORCLPDB1) instead.", "Continue anyway"):
            return
        name, p1, p2, q = QLineEdit(), PasswordEdit(), PasswordEdit(), QLineEdit("UNLIMITED")
        perm, temp = [n for n, k in self.ts if k == "PERMANENT"], [n for n, k in self.ts if k == "TEMPORARY"]
        ts, tmp = combo(perm), combo(temp)
        ts.setCurrentText("USERS")
        boxes = [QCheckBox(p) for p in ora.SYSTEM_PRIVILEGES[:9]]
        for b in boxes[:7]:
            b.setChecked(True)
        out = []

        def check():
            if p1.text() != p2.text():
                return "The two passwords are not the same."
            out[:] = ora.sql_create_user(name.text(), p1.text(), ts.currentText(), tmp.currentText(), q.text(), [b.text() for b in boxes if b.isChecked()])
        d = Dialog(self, "New user", "Continue", check=check)
        d.body.addLayout(form(("Username", name), ("Password", p1), ("Repeat password", p2), ("Default tablespace", ts), ("Temporary tablespace", tmp), ("Quota", q)))
        d.body.addWidget(label("Privileges (DBA is never granted automatically)", "muted"))
        for b in boxes:
            d.body.addWidget(b)
        if d.exec():
            self.change("Create user", out, done="User created.")

    def _password(self):
        r = self._user(True)
        if not r:
            return
        p1, p2 = PasswordEdit(), PasswordEdit()
        d = Dialog(self, f"New password for {r['username']}", "Continue",
                   check=lambda: "The two passwords are not the same." if p1.text() != p2.text() else (ora.oracle_password(p1.text()), None)[1])
        d.body.addLayout(form(("Password", p1), ("Repeat password", p2)))
        if d.exec():
            self.change("Change password", ora.sql_alter_user(r["username"], password=p1.text()), done="Password changed.")

    def _lock(self, on):
        r = self._user(not on)
        if r:
            self.change("Lock user" if on else "Unlock user", ora.sql_alter_user(r["username"], lock=on))

    def _space(self):
        r = self._user()
        if not r:
            return
        ts, tmp, q = combo([n for n, k in self.ts if k == "PERMANENT"]), combo([n for n, k in self.ts if k == "TEMPORARY"]), QLineEdit("UNLIMITED")
        ts.setCurrentText(r["default_tablespace"]), tmp.setCurrentText(r["temporary_tablespace"])
        out = []
        d = Dialog(self, f"Storage for {r['username']}", "Continue", check=lambda: out.__setitem__(slice(None), ora.sql_alter_user(
            r["username"], tablespace=ts.currentText(), temp=tmp.currentText(), quota_text=q.text())))
        d.body.addLayout(form(("Default tablespace", ts), ("Temporary tablespace", tmp), ("Quota on it", q)))
        if d.exec():
            self.change("Change storage", out)

    def _grant(self):
        r = self._user()
        if not r:
            return
        c = combo(ora.SYSTEM_PRIVILEGES + ["CONNECT", "RESOURCE", "SELECT_CATALOG_ROLE", "DBA"])
        c.setEditable(True)
        d = Dialog(self, f"Grant to {r['username']}", "Continue", check=lambda: (ora.privilege(c.currentText()), None)[1])
        d.body.addLayout(form(("Role or privilege", c)))
        d.body.addWidget(label("Grant only what the application needs. DBA gives full control of the database.", "warning", True))
        if d.exec():
            p = ora.privilege(c.currentText())
            self.change("Grant", [f"GRANT {p} TO {ora.quoted(r['username'])}"], danger=p == "DBA")

    def _revoke(self):
        r, p = self._user(), self.priv.current()
        if r and not p:
            return toast(self, "Select a privilege in the lower list first.", "warning")
        if r and p["kind"] in ("Role", "System"):
            self.change("Revoke", [f"REVOKE {ora.privilege(p['privilege'])} FROM {ora.quoted(r['username'])}"], True)
        elif r:
            show_info(self, "Revoke object privileges and quotas in the SQL Workspace, or set the quota to 0.")

    def _drop(self):
        r = self._user()
        if r and confirm_typed(self, "Drop user and all its data", f"All tables, code and data of {r['username']} ({format_bytes(r['size'])}) are permanently deleted. "
                               "Make a schema backup first.", r["username"], "Continue"):
            self.change("Drop user", [f"DROP USER {ora.quoted(r['username'])} CASCADE"], True, "User dropped.")


class TablespacesPage(OraclePage):
    title, subtitle = "Tablespaces", "Percent is measured against the maximum size, including autoextend"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("New tablespace", self._new, "primary", "add")
        self.alert = self.add(label("", "warning", True))
        self.alert.hide()
        b = format_bytes
        self.table = DataTable([("Tablespace", "name"), ("Contents", "contents"), ("Used", "used", b), ("Free", "free", b), ("Allocated", "allocated", b), ("Maximum", "max_size", b),
                                ("% of maximum", "percent", lambda v: f"{v:.1f}%"), ("Autoextend", "autoextend"), ("Status", "status")], empty="No tablespaces.")
        self.table.selected.connect(self._details)
        self.files = DataTable([("Datafile", "file_name"), ("Size", "bytes", b), ("Maximum", "maxbytes", b), ("Autoextend", "autoextensible"), ("Status", "status")], search=False, empty="Select a tablespace.")
        self.owners = DataTable([("Schema", "owner"), ("Size", "bytes", b), ("Segments", "segments")], search=False, empty="No segments.")
        tabs = QTabWidget()
        tabs.addTab(self.files, "Datafiles"), tabs.addTab(self.owners, "Used by schema")
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.table), split.addWidget(tabs)
        split.setSizes([380, 230])
        add, size, auto = button("Add datafile…", self._add), button("Resize…", self._resize), button("Autoextend…", self._auto)
        self.table.tools(add), self.table.needs(add)
        self.files.tools(size, auto), self.files.needs(size, auto)
        self.add(split, 1)

    def refresh(self):
        def show(rows):
            self.fine()
            self.table.set_rows(rows)
            full = [r for r in rows if r["percent"] >= 85 and r["contents"] != "TEMPORARY"]
            self.alert.setText("Almost full: " + ", ".join(f"{r['name']} ({r['percent']:.0f}%)" for r in full) + ". Inserts and imports can fail with ORA-01653, ORA-01652 or wait with ORA-39171. "
                               "Add a datafile or raise its maximum, after checking the free disk space.")
            self.alert.setVisible(bool(full))
            self._details()
        self.db(ora.tablespaces, show)

    def _details(self):
        r = self.table.current()
        if r:
            self.db(lambda s: (ora.datafiles(s, r["name"]), ora.tablespace_owners(s, r["name"])), lambda x: (self.files.set_rows(x[0]), self.owners.set_rows(x[1])))

    def _dialog(self, title, fields, build, danger=False):
        out = []
        d = Dialog(self, title, "Continue", check=lambda: out.__setitem__(slice(None), [build()]), width=620)
        d.body.addLayout(form(*fields))
        d.body.addWidget(label("Paths are on the database server (inside the container), not on Windows. Check free disk space first.", "muted", True))
        if d.exec():
            self.change(title, out, danger)

    def _next_path(self, name):
        import re
        files = [f["file_name"] for f in self.files.data]
        base = files[0].rsplit("/", 1)[0] if files else "/opt/oracle/oradata"
        n = len(files) + 1
        while f"{base}/{name.lower()}{n:02d}.dbf" in files:
            n += 1
        return f"{base}/{re.sub(r'[^a-z0-9_]', '', name.lower())}{n:02d}.dbf"

    def _new(self):
        name, path, size, nxt, mx = QLineEdit(), QLineEdit(self._next_path("app_data")), QLineEdit("200M"), QLineEdit("100M"), QLineEdit("10G")
        self._dialog("New tablespace", [("Name", name), ("Datafile", path), ("Size", size), ("Grow by", nxt), ("Maximum size", mx)],
                     lambda: ora.sql_create_tablespace(name.text(), path.text(), size.text(), nxt.text(), mx.text()))

    def _add(self):
        r = self.need(self.table, "a tablespace")
        if r:
            path, size, nxt, mx = QLineEdit(self._next_path(r["name"])), QLineEdit("200M"), QLineEdit("100M"), QLineEdit("10G")
            self._dialog("Add datafile", [("Datafile", path), ("Size", size), ("Grow by", nxt), ("Maximum size", mx)],
                         lambda: ora.sql_add_datafile(r["name"], path.text(), size.text(), nxt.text(), mx.text(), r["contents"] == "TEMPORARY"))

    def _file(self):
        return self.table.current(), self.need(self.files, "a datafile in the lower list")

    def _resize(self):
        t, f = self._file()
        if f:
            size = QLineEdit(f"{max(1, f['bytes'] // 1024 ** 2)}M")
            self._dialog("Resize datafile", [("Datafile", label(f["file_name"])), ("New size", size)], lambda: ora.sql_resize_datafile(f["file_name"], size.text(), t["contents"] == "TEMPORARY"))

    def _auto(self):
        t, f = self._file()
        if f:
            on, nxt, mx = QCheckBox("Grow automatically"), QLineEdit("100M"), QLineEdit("10G")
            on.setChecked(True)
            self._dialog("Autoextend", [("Datafile", label(f["file_name"])), ("", on), ("Grow by", nxt), ("Maximum size", mx)],
                         lambda: ora.sql_autoextend(f["file_name"], on.isChecked(), nxt.text(), mx.text(), t["contents"] == "TEMPORARY"))


class HealthPage(OraclePage):
    title, subtitle = "Database Health", "Read-only checks"

    def build(self):
        self.action("Run Health Check", self.refresh, "primary", "health")
        self.facts = self.add(Card("Database"))
        self.text = self.facts.add(label("", "", True))
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.table = self.add(DataTable([("Check", "check"), ("Result", "status"), ("Details", "detail")], search=False, status_keys=["status"], empty="Press Run Health Check."), 1)

    def refresh(self):
        self.text.setText("Checking…")

        def show(h):
            self.fine()
            i = h["info"]
            self.text.setText(f"{i['name']} · {i.get('container', '')} · Oracle {i['version']}\nStarted: {i.get('started', 'unknown')}    Archive mode: {i.get('log_mode', 'unknown')}    "
                              f"Character set: {i['charset']} / {i['ncharset']}")
            self.table.set_rows([{"check": a, "status": b, "detail": c} for a, b, c in h["checks"]])
        self.db(ora.health, show, lambda e: (self.problem(e), self.text.setText(str(e))))


class DbMonitorPage(OraclePage):
    title, subtitle = "Database Monitor", "Uses only views that need no extra Oracle license pack"
    TABS = ["sessions", "storage", "archive", "performance"]

    def build(self):
        self.pause = QCheckBox("Refresh automatically")
        self.pause.setChecked(True)
        self.actions.addWidget(self.pause)
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.tabs = QTabWidget()
        b = format_bytes
        self.sessions = DataTable([("SID", "sid"), ("Serial", "serial"), ("User", "username"), ("Status", "status"), ("Blocked by", "blocking_session"), ("Program", "program"), ("Machine", "machine"),
                                   ("Waiting for", "event"), ("Seconds in state", "idle_seconds"), ("SQL ID", "sql_id")], status_keys=["status"], empty="No user sessions, or this user may not see them.")
        self.storage = DataTable([("Tablespace", "name"), ("Used", "used", b), ("Allocated", "allocated", b), ("Maximum", "max_size", b), ("% of maximum", "percent", lambda v: f"{v:.1f}%")], empty="No data.")
        arc = QWidget()
        v = QVBoxLayout(arc)
        self.arc_text = label("", "", True)
        self.arc = DataTable([("Destination", "dest_name"), ("Status", "status"), ("Path", "destination"), ("Error", "error")], search=False, status_keys=["status"], empty="No archive destinations.")
        self.fra = DataTable([("Kind of file", "file_type"), ("% used", "percent_space_used"), ("% reclaimable", "percent_space_reclaimable"), ("Files", "number_of_files")], search=False, empty="No Fast Recovery Area.")
        for w in (self.arc_text, self.arc, self.fra):
            v.addWidget(w)
        self.perf = DataTable([("Statistic since the instance started", "name"), ("Value", "value", lambda x: f"{x:,.0f}"), ("Per second now", "rate", lambda x: "" if x is None else f"{x:,.1f}")], empty="No data.")
        for w, n in ((self.sessions, "Active Sessions"), (self.storage, "Storage"), (arc, "Archive Log"), (self.perf, "Performance")):
            self.tabs.addTab(w, n)
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        self.add(self.tabs, 1)
        self.last, self.busy = {}, False
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.refresh() if self.pause.isChecked() and self.isVisible() and not self.window().isMinimized() else None)
        self.timer.start(self.ctx.settings.perf["refresh"] * 1000)

    def on_show(self, tab="", **kw):
        if tab and self.tabs.currentIndex() != self.TABS.index(tab):
            self.tabs.setCurrentIndex(self.TABS.index(tab))
        else:
            self.refresh()

    def refresh(self):
        if self.busy:
            return
        self.busy, tab = True, self.TABS[self.tabs.currentIndex()]
        fn = {"sessions": lambda s: ora.sessions(s) or [], "storage": ora.tablespaces, "archive": ora.archive, "performance": ora.performance}[tab]

        def show(r):
            self.busy = False
            self.fine()
            if tab == "archive":
                self.arc_text.setText(f"Archive mode: {r['mode'] or 'not visible to this user'}" + (f"\nFast Recovery Area: {r['fra_dest']}, {r['fra_percent']:.0f}% used" if r["fra_percent"] is not None else "")
                                      + "\nNever delete archive logs by hand. Use RMAN after a good backup.")
                self.arc.set_rows(r["dests"]), self.fra.set_rows(r["usage"])
            elif tab == "performance":
                import time
                now = time.time()
                old, t0 = self.last.get(self.ctx.active_name, ({}, 0))
                for x in r:
                    x["rate"] = (x["value"] - old[x["name"]]) / (now - t0) if x["name"] in old and x["name"] not in ("SGA", "PGA allocated") and now > t0 else None
                self.last[self.ctx.active_name] = ({x["name"]: x["value"] for x in r}, now)
                self.perf.set_rows(r)
            else:
                getattr(self, tab).set_rows(r)

        def fail(e):
            self.busy = False
            self.problem(e)
        self.db(fn, show, fail)


class CharsetPage(OraclePage):
    title, subtitle = "Khmer and Unicode", "Check that this database stores Khmer correctly"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        c = Card("Database character sets")
        self.info = c.add(label("", "", True))
        self.report = c.add(QListWidget())
        self.report.setWordWrap(True)
        self.report.setMinimumHeight(150)
        self.add(c, 1)
        d = Card("Khmer test")
        d.add(label("The text is sent to the database, converted to its character sets and read back. Nothing is stored.", "muted", True))
        self.text = QLineEdit(ora.KHMER_SAMPLE)
        f = self.text.font()
        f.setPointSize(14)
        self.text.setFont(f)
        d.add(row(self.text, button("Test", self._test, "primary"), stretch=False))
        self.out = d.add(label("", "", True))
        self.out.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.add(d)
        bind(self.report, lambda: [self.report.item(i).setIcon(icon(*self.report.item(i).data(Qt.UserRole))) for i in range(self.report.count()) if self.report.item(i).data(Qt.UserRole)])
        h = Section("If Khmer looks wrong", "Boxes, question marks or wrong symbols")
        h.add(label("• Boxes instead of letters: the font is missing, but the data is fine. Install the Khmer font in Windows > Optional features.\n"
                    "• Question marks (? or ¿): the text was converted to a character set without Khmer. The original text is lost and must be entered again.\n"
                    "• Wrong symbols: the program that saved the text used another NLS_LANG. Use  .AL32UTF8  in every client.\n"
                    "• CSV files from this application are UTF-8 with a mark that Excel understands. SQL files are read and saved as UTF-8.", "", True))
        self.add(h)

    def refresh(self):
        import locale
        marks = {"ok": "check", "warning": "alert", "error": "alert", "info": "info"}

        def show(i):
            self.fine()
            self.info.setText(f"NLS_CHARACTERSET: {i['charset']}        NLS_NCHAR_CHARACTERSET: {i['ncharset']}\nNLS_LANGUAGE: {i['language']}        NLS_TERRITORY: {i['territory']}\n"
                              f"This application talks to Oracle in UTF-8. Code page of the system: {locale.getpreferredencoding(False)}")
            self.report.clear()
            for kind, text in ora.charset_report(i):
                self.report.addItem(text)
                it = self.report.item(self.report.count() - 1)
                it.setData(Qt.UserRole, (marks[kind], status_key(kind)))
                it.setIcon(icon(marks[kind], status_key(kind)))
        self.db(ora.charset_info, show)

    def _test(self):
        text = self.text.text()

        def show(r):
            line = lambda n, k: f"{n}: {r[k]}    {'✓ identical' if r[k + '_ok'] else '✗ DIFFERENT - this type cannot store the text'}"
            self.out.setText(f"Sent: {r['sent']}\n{line('VARCHAR2', 'varchar2')}\n{line('NVARCHAR2', 'nvarchar2')}\nStored bytes: {r['bytes']}")
            tint(self.out, "ok" if r["varchar2_ok"] else "error")
        if text:
            self.db(lambda s: ora.khmer_round_trip(s, text), show)
