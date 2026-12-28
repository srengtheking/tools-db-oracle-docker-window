"""Backup, restore, dump files, migration, scheduler and job history."""

import datetime
import re
import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QRadioButton, QSpinBox, QSplitter, QDateEdit, QTimeEdit, QVBoxLayout, QWidget)
from PySide6.QtCore import QDate, QTime

from app import system
from app.backup_manager import BackupManager
from app.core.jobs import JobFailed
from app.services import dumpfiles, migration, remote_backup, remote_restore, scheduler
from app.services import oracle_service as ora
from app.ui.pages.dashboard import when
from app.ui.theme import C
from app.ui.widgets import (Card, DataTable, Dialog, JobPanel, LogView, Page, PasswordEdit, PathEdit, ask_text, button, combo, confirm, confirm_typed, flow, form, label, with_actions, Section,
                            open_folder, row, scroll, show_error, show_info, text_dialog, toast)
from app.utils import format_bytes

COMPRESS = [("GZIP file (.dmp.gz), recommended", "GZIP"), ("ZIP file (.zip)", "ZIP"), ("None", ""), ("Oracle: metadata only", "METADATA_ONLY"),
            ("Oracle: everything (needs the Advanced Compression license)", "ORACLE_NATIVE")]


def ask_unencrypted(page, prof, private) -> bool:
    """A dump over an unprotected network only with the user's consent."""
    if private or ora.is_this_computer(prof):
        return True
    return confirm(page, "This connection is not encrypted", f"The dump holds your data in readable form. Between this computer and {prof.get('host')}, others on the network could read it.\n\n"
                   "Safer: turn on 'Encrypted connection (TLS)' in Connections, or use a VPN.", "Send it anyway", True)


def server_folders(page, prof, box, note, then=lambda private: None):
    """Fill box with the folders of the server that this user may use."""
    name, before = page.ctx.active_name, box.currentData()
    note.setText("Reading the folders of the server…")

    def read():
        with ora.session(prof, 30) as s:
            return remote_restore.directories(s), ora.encrypted(s, prof)

    def show(r):
        if name != page.ctx.active_name:
            return
        box.clear()
        for d in r[0]:
            box.addItem(f"{d['name']}  ({d['path']})", d["name"])
        box.setCurrentIndex(max(0, box.findData(before)))
        note.setText("" if r[0] else "This user may not use any folder on the server. Its administrator can allow one with GRANT READ, WRITE ON DIRECTORY.")
        then(r[1])
    page.run(read, show, lambda e: (box.clear(), note.setText(f"The server could not be reached: {e}")) if name == page.ctx.active_name else None)


def need_container(page) -> bool:
    if page.ctx.profile().get("container"):
        return True
    show_error(page, "This runs inside the database's Docker container, and this connection has none. "
                     "For a database on another server, use Back Up and Restore.", "Not available for this connection")
    return False


class NamePicker(QWidget):
    """Comma-separated names with a chooser that reads them from the database."""
    def __init__(self, page, what):
        super().__init__()
        self.page, self.what = page, what
        self.edit = QLineEdit()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.edit, 1)
        h.addWidget(button("Choose…", self._choose))

    def text(self):
        return self.edit.text().strip()

    def _choose(self):
        prof, tables = self.page.ctx.profile(), self.what() == "TABLES"

        def work():
            with ora.session(prof) as s:
                if tables:
                    return [{"name": f"{r['owner']}.{r['table_name']}"} for r in s.rows(
                        "SELECT owner, table_name FROM all_tables WHERE owner IN (SELECT username FROM all_users WHERE oracle_maintained='N') ORDER BY 1, 2", 20000)]
                return [{"name": r["username"]} for r in ora.schemas(s)]

        def show(rows):
            t = DataTable([("Name", "name")], multi=True, empty="Nothing found.")
            t.set_rows(rows)
            t.setMinimumHeight(360)
            d = Dialog(self.page, "Choose tables" if tables else "Choose schemas", "Use selected")
            d.body.addWidget(label("Hold Ctrl or Shift to select several.", "muted")), d.body.addWidget(t)
            if d.exec():
                self.edit.setText(",".join(r["name"] for r in t.selection()))
        self.page.run(work, show)


class BackupPage(Page):
    title, subtitle = "Back Up", "Save the database, or a part of it, to a dump file"

    def build(self):
        self.action("Open folder", lambda: self.guard(open_folder, self.ctx.profile().get("windows_dump_path")), icon_name="folder")
        split = QSplitter()
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(14)
        c = Card("What to back up")
        self.who = c.add(label("", "muted", True))
        self.server_box, self.folder, self.local, self.server_note = QWidget(), combo([]), PathEdit(), label("", "muted", True)
        sv = QVBoxLayout(self.server_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addLayout(form(("Folder on the server", self.folder), ("Save to this computer", self.local)))
        sv.addWidget(self.server_note)
        self.folder.setToolTip("The dump is written here first, then copied to this computer and removed from the server.")
        c.add(self.server_box)
        self.mode = combo([("Full database", "FULL"), ("Schemas", "SCHEMA"), ("Tables", "TABLES")])
        self.target = NamePicker(self, lambda: self.mode.currentData())
        self.content = combo([("Structure and data", "ALL"), ("Structure only", "METADATA_ONLY"), ("Data only", "DATA_ONLY")])
        self.prefix, self.compress = QLineEdit("ORACLE_BACKUP"), combo(COMPRESS)
        f = c.add(form(("Back up", self.mode), ("Names", self.target), ("File name starts with", self.prefix), ("Compression", self.compress)))
        self.mode.currentIndexChanged.connect(lambda _: f.setRowVisible(self.target, self.mode.currentData() != "FULL"))
        f.setRowVisible(self.target, False)
        v.addWidget(c)
        a = Section("More options", "The defaults suit most backups")
        self.consistent = QCheckBox("Consistent: all data as of the start of the backup")
        self.consistent.setChecked(True)
        self.parallel, self.split_size, self.version = QSpinBox(), QLineEdit(), QLineEdit()
        self.parallel.setRange(1, 16)
        self.split_size.setPlaceholderText("Off. Example: 2G"), self.version.setPlaceholderText("Same as this database. Example for 12c: 12.2")
        self.include, self.exclude = QLineEdit(), QLineEdit()
        self.include.setPlaceholderText("TABLE:\"IN ('A','B')\"  - separate several with ;"), self.exclude.setPlaceholderText("STATISTICS; GRANT")
        a.add(self.consistent)
        a.add(form(("Content", self.content), ("Parallel workers", self.parallel), ("Split files at", self.split_size), ("For older version", self.version), ("Include only", self.include), ("Exclude", self.exclude)))
        a.add(label("More than one worker needs Enterprise Edition. Split backups are kept as plain files. Use either Include or Exclude.", "muted", True))
        v.addWidget(a)
        v.addStretch(1)
        split.addWidget(with_actions(inner, button("Start backup", self._start, "primary", "backup"), button("Preview command", self._preview)))
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(self._done)
        self.files = DataTable([("Existing backups", "name"), ("Size", "size", format_bytes), ("Modified", "modified")], empty="No dump files in the dump folder yet.", fit=True)
        rv.addWidget(self.panel, 1), rv.addWidget(self.files, 1)
        split.addWidget(right)
        split.setSizes([560, 560])
        self.add(split, 1)

    def on_show(self, **kw):
        p = self.ctx.profile()
        self.remote, self.private = remote_restore.is_remote(p), False
        self.server_box.setVisible(self.remote)
        for w in (self.parallel, self.split_size):
            w.setEnabled(not self.remote)
            w.setToolTip("Not available for a database on another server" if self.remote else "")
        if self.remote:
            self.who.setText(f"{self.ctx.active_name} · {p.get('host')}:{p.get('port')} · service {p.get('service')}")
            if not self.local.text():
                self.local.setText(p.get("windows_dump_path") or self.ctx.settings["remote_backup_folder"])
            self._list_local()
            return server_folders(self, p, self.folder, self.server_note, lambda private: setattr(self, "private", private))
        folder = p.get("windows_dump_path", "")
        try:
            free = f"{format_bytes(shutil.disk_usage(folder).free)} free" if folder else "found automatically from the container"
        except OSError:
            free = "folder not found; it will be detected from the container"
        self.who.setText(f"{self.ctx.active_name} · container {p.get('container') or 'none'} · service {p.get('service')}\nDestination: {folder or system.words('Windows dump folder')} ({free})")
        self.files.set_rows([f for f in dumpfiles.scan({folder: ""}) if f["kind"].startswith("Dump")] if folder else [])

    def _list_local(self):
        folder = self.local.text()
        self.files.set_rows([f for f in dumpfiles.scan({folder: ""}) if f["kind"].startswith("Dump")] if folder else [])

    def _remote_options(self):
        return {**self._extra(), "mode": self.mode.currentData(), "target": self.target.text(), "prefix": self.prefix.text().strip(), "compression": self.compress.currentData(),
                **({"parallel": 1, "filesize": ""} if self.remote else {})}

    def _start_remote(self):
        prof, name, folder, local = self.ctx.profile(), self.ctx.active_name, self.folder.currentData(), self.local.text().strip()
        try:
            o = self._remote_options()
            remote_backup.plan(o, prof.get("username", ""))
        except ValueError as e:
            return show_error(self, str(e), "Check the options")
        if not folder:
            return show_error(self, self.server_note.text() or "Choose a folder on the server.", "No folder on the server")
        if not Path(local or "?").is_dir():
            return show_error(self, "Choose an existing folder on this computer.", "Where should the backup go?")
        what = "the full database" if o["mode"] == "FULL" else o["target"]
        if not confirm(self, "Start this backup?", f"Back up {what} from '{name}' on {prof.get('host')}.\nThe dump is written to {folder} on the server, copied to {local}, and then removed from the server.", "Start backup") \
                or not ask_unencrypted(self, prof, self.private):
            return
        self.ctx.settings.set("remote_backup_folder", local)
        private = self.private

        def work(j):
            path = remote_backup.backup(j, prof, folder, local, o, not private)
            self.ctx.config.update_timestamp(name, "last_backup", f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}")
            return path
        self.panel.watch(self.ctx.jobs.submit(f"Backup {what} ({name})", "backup", work, meta={"profile": name}))

    def _extra(self):
        if self.include.text().strip() and self.exclude.text().strip():
            raise ValueError("Use either Include or Exclude, not both.")
        return {"content": self.content.currentData(), "parallel": self.parallel.value(), "filesize": self.split_size.text().strip(), "version": self.version.text().strip(),
                "include": self.include.text(), "exclude": self.exclude.text(), "consistent": self.consistent.isChecked() and self.content.currentData() != "METADATA_ONLY"}

    def _params(self):
        comp = self.compress.currentData()
        return BackupManager.build_expdp_params("PREVIEW.DMP", "PREVIEW.LOG", self.mode.currentData(), self.target.text(), comp if comp in ("ORACLE_NATIVE", "METADATA_ONLY") else "", self._extra())

    def _preview(self):
        def go():
            p = self.ctx.profile()
            if self.remote:
                return text_dialog(self, "Data Pump settings", f"DBMS_DATAPUMP export on {p.get('host')}, folder {self.folder.currentData()}\n\n" + remote_restore.describe(remote_backup.plan(self._remote_options(), p.get("username", ""))), 640, 380)
            text = f"docker exec -i {p.get('container')} expdp parfile=<sent privately>\n\nUSERID={p.get('username')}/********@{p.get('service')}\n" + "\n".join(self._params())
            text_dialog(self, "Data Pump parameters", re.sub(r"PREVIEW", re.sub(r"[^A-Za-z0-9_]", "_", self.prefix.text()).upper() + "_<date>_<time>", text), 640, 380)
        self.guard(go)

    def _start(self):
        if self.remote:
            return self._start_remote()
        if not need_container(self):
            return
        try:
            self._params()
        except ValueError as e:
            return show_error(self, str(e), "Check the options")
        prof, name, mode, comp = self.ctx.profile(), self.ctx.active_name, self.mode.currentData(), self.compress.currentData()
        target, prefix, extra = self.target.text(), self.prefix.text().strip() or "ORACLE_BACKUP", self._extra()
        what = "the full database" if mode == "FULL" else target
        if not confirm(self, "Start this backup?", f"Back up {what} from '{name}'.\nDestination: {prof.get('windows_dump_path') or 'the mapped dump folder'}", "Start backup"):
            return

        def work(j):
            ok, msg, path = self.ctx.backup(prof).execute_backup(prof, j.log, lambda t, p: j.status(t), j.stop_event, mode, target, prefix, bool(comp), comp or "GZIP", extra, name)
            if not ok:
                raise JobFailed(msg)
            j.log(msg)
            if re.search(r"completed with \d+ error", "\n".join(j.lines)):
                j.warn("Data Pump reported errors. Read the log before you rely on this backup.")
            return str(path)
        self.panel.watch(self.ctx.jobs.submit(f"Backup {what} ({name})", "backup", work, meta={"profile": name}))

    def _done(self, job):
        self.on_show()
        self.win.reload_profiles()


class RestorePage(Page):
    title, subtitle = "Restore", "Choose a dump file on the left, then what to do with it on the right"

    def build(self):
        self.action("Refresh", self.on_show, icon_name="refresh")
        self.action("Add dump file…", self._copy_in, icon_name="import")
        self.schemas, self.busy, self.remote, self.extra = {}, False, False, []
        split = QSplitter()
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 8, 0)
        self.files = DataTable([("Dump file", "name"), ("Size", "size", format_bytes), ("Modified", "modified")], empty="No dump files yet. Use Add dump file.", multi=True, fit=True)
        self.files.selected.connect(self._picked)
        v.addWidget(self.files, 1)
        self.checks = [button("Read contents", self._detect, icon_name="search", tip="Lists the schemas in the dump. Changes nothing."), button("Validate file", self._validate), button("Extract SQL…", self._sqlfile)]
        self.files.needs(*self.checks)
        v.addWidget(flow(*self.checks))
        self.found = label("", "muted", True)
        v.addWidget(self.found)
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(lambda j: self.win.reload_profiles())
        v.addWidget(self.panel, 1)
        split.addWidget(left)
        inner = QWidget()
        r = QVBoxLayout(inner)
        r.setContentsMargins(0, 0, 8, 0)
        r.setSpacing(14)
        c = Card("What to restore")
        self.who = c.add(label("", "muted", True))
        self.folder, self.on_server = combo([]), QLineEdit()
        self.on_server.setPlaceholderText("Optional. Leave empty to upload the file you select on the left")
        self.server_note = label("", "muted", True)
        self.server_box = QWidget()
        sv = QVBoxLayout(self.server_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addLayout(form(("Folder on the server", self.folder), ("File already there", self.on_server)))
        sv.addWidget(self.server_note)
        c.add(self.server_box)
        self.mode, self.names = combo([("Everything in the dump", "FULL"), ("Schemas", "SCHEMA"), ("Tables", "TABLES")]), QLineEdit()
        self.names.setPlaceholderText("Separate several names with a comma")
        self.content = combo([("Structure and data", "ALL"), ("Structure only", "METADATA_ONLY"), ("Data only", "DATA_ONLY")])
        self.s_old, self.s_new, self.t_old, self.t_new = (QLineEdit() for _ in range(4))
        for w, p in ((self.s_old, "Name in the dump"), (self.s_new, "New name"), (self.t_old, "Name in the dump"), (self.t_new, "New name")):
            w.setPlaceholderText(p)
        f = c.add(form(("Restore", self.mode), ("Names", self.names), ("Rename schema", row(self.s_old, label("→"), self.s_new, stretch=False))))
        self.mode.currentIndexChanged.connect(lambda _: f.setRowVisible(self.names, self.mode.currentData() != "FULL"))
        f.setRowVisible(self.names, False)
        r.addWidget(c)
        e = Card("If a table already exists")
        self.actions_ = {}
        for key, text in (("SKIP", "Skip it (safe, nothing is changed)"), ("APPEND", "Add the rows of the dump to it"),
                          ("TRUNCATE", "Delete its rows, then load"), ("REPLACE", "Drop the table, then create it again"),
                          ("DROP", "Drop the whole schema first")):
            self.actions_[key] = e.add(QRadioButton(text))
        self.actions_["SKIP"].setChecked(True)
        self.danger = e.add(label("", "warning", True))
        for b in self.actions_.values():
            b.toggled.connect(lambda _: self._explain())
        r.addWidget(e)
        o = Section("More options", "New schema password, tablespaces, filters")
        self.no_stats, self.no_cons, self.dba = QCheckBox("Skip optimizer statistics"), QCheckBox("Disable constraints while loading data"), QCheckBox("Give a newly created schema the DBA role (not recommended)")
        self.new_pwd, self.parallel = PasswordEdit(), QSpinBox()
        self.new_pwd.setPlaceholderText("Used only if the schema does not exist yet")
        self.parallel.setRange(1, 16)
        self.include, self.exclude, self.datafile = QLineEdit(), QLineEdit(), QLineEdit()
        self.datafile.setPlaceholderText("'/old/file.dbf':'/new/file.dbf'")
        o.add(self.no_stats), o.add(self.no_cons)
        o.add(form(("Password for a new schema", self.new_pwd), ("Content", self.content), ("Rename tablespace", row(self.t_old, label("→"), self.t_new, stretch=False))))
        o.add(self.dba)
        o.add(form(("Parallel workers", self.parallel), ("Include only", self.include), ("Exclude", self.exclude), ("Remap datafile", self.datafile)))
        r.addWidget(o)
        r.addStretch(1)
        self.drop = button("Drop a schema…", self._drop, "danger")
        right = with_actions(inner, button("Start restore", self._start, "primary", "restore"), button("Preview command", self._preview), None, self.drop)
        right.layout().setContentsMargins(12, 0, 0, 0)
        split.addWidget(right)
        split.setSizes([470, 650])
        self.add(split, 1)

    def _explain(self):
        k = self._action()
        self.danger.setText({"SKIP": "", "APPEND": "Rows can be duplicated, or fail on primary keys.", "TRUNCATE": "Existing rows in these tables are permanently deleted.",
                             "REPLACE": "Existing tables with the same names, and their rows, are permanently deleted.",
                             "DROP": "Every table, program and row of the target schema is permanently deleted before the import."}[k])

    def _action(self):
        return next(k for k, b in self.actions_.items() if b.isChecked())

    def on_show(self, file="", **kw):
        p = self.ctx.profile()
        self.remote = remote_restore.is_remote(p)
        self.server_box.setVisible(self.remote)
        for b in (*self.checks, self.drop, self.actions_["DROP"], self.no_cons):
            b.setVisible(not self.remote)
        if self.remote:
            return self._show_remote(p)
        folder = p.get("windows_dump_path", "")
        self.who.setText(f"Target: {self.ctx.active_name} · container {p.get('container') or 'none'} · service {p.get('service')}\nDump folder: {folder or 'not set'}")
        self.files.set_rows([f for f in dumpfiles.scan({folder: ""}) if f["kind"].startswith("Dump")] if folder else [])
        if file:
            for i in range(self.files.table.rowCount()):
                if self.files._row_data(i)["name"] == file:
                    self.files.table.clearSelection(), self.files.table.selectRow(i)

    def _show_remote(self, p):
        """The database is on another server: any dump on this computer can be uploaded through the connection."""
        if self._action() == "DROP":
            self.actions_["SKIP"].setChecked(True)
        self.no_cons.setChecked(False)
        self.who.setText(f"Target: {self.ctx.active_name} · {p.get('host')}:{p.get('port')} · service {p.get('service')}")
        self.found.setText("The dump is uploaded to the server when the restore starts, and removed from there at the end.")
        folders = {x["windows_dump_path"]: n for n, x in self.ctx.config.get_all_profiles().items() if x.get("windows_dump_path")}
        rows = [f for f in dumpfiles.scan(folders) if f["kind"].startswith("Dump")]
        rows += [f for f in self.extra if Path(f["path"]).exists() and f["path"] not in [r["path"] for r in rows]]
        self.files.set_rows(rows)
        self.private = False
        server_folders(self, p, self.folder, self.server_note, lambda private: setattr(self, "private", private))

    def _start_remote(self):
        prof, name, folder = self.ctx.profile(), self.ctx.active_name, self.folder.currentData()
        there = [n.strip() for n in self.on_server.text().split(",") if n.strip()]
        rows = [] if there else sorted(self.files.selection(), key=lambda r: r["name"])
        if not there and not self._file():
            return
        if not folder:
            return show_error(self, self.server_note.text() or "Choose a folder on the server.", "No folder on the server")
        try:
            o = self._options()
            p = remote_restore.plan(o, prof.get("username", ""))
        except ValueError as e:
            return show_error(self, str(e), "Check the options")
        if not self.allow_change("Restore"):
            return
        k, what = self._action(), ", ".join(there or [r["name"] for r in rows])
        renamed = ", ".join(f"{a} → {b}" for a, b in p["schema_map"])
        schemas = (", ".join(p["schemas"]) or "every schema in the dump") + (f" (renamed: {renamed})" if renamed else "")
        size = "It is already on the server." if there else f"{format_bytes(sum(r['size'] for r in rows))} will be uploaded to {folder} on the server."
        if not confirm(self, "Restore to another server?", f"{what}\nTarget: '{name}' ({prof.get('environment', 'Local')}) on {prof.get('host')}\nSchemas: {schemas}\n{size}\n\n"
                       f"Existing tables: {self.actions_[k].text()}\n{self.danger.text()}", "Start restore", k in ("TRUNCATE", "REPLACE")):
            return
        if rows and not ask_unencrypted(self, prof, self.private):
            return
        paths, private = [r["path"] for r in rows], self.private
        self.panel.watch(self.ctx.jobs.submit(f"Restore {what} ({name})", "restore", lambda j: remote_restore.restore(j, prof, folder, paths, o, there, not private), meta={"profile": name}))

    def _file(self):
        s = sorted(r["name"] for r in self.files.selection())
        if not s:
            toast(self, "Select a dump file in the list first.", "warning")
        elif len(s) > 1 and any(not n.lower().endswith(".dmp") for n in s):
            show_error(self, "Several files can only be used together when they are the .DMP parts of one backup.")
            return ""
        return ",".join(s)

    def _picked(self):
        names = ",".join(sorted(r["name"] for r in self.files.selection()))
        if self.remote:
            return
        s = self.schemas.get(names)
        self.found.setText(f"Schemas in this dump: {', '.join(s)}" if s else "Press 'Read contents' to see which schemas are in the dump." if names else "")
        if s and len(s) == 1 and not self.s_old.text():
            self.s_old.setPlaceholderText(s[0])

    def _detect(self, then=None):
        f = self._file()
        if not f or not need_container(self):
            return
        if "," not in f and not f.lower().endswith(".dmp"):
            return toast(self, "Compressed dumps are read when the restore starts. 'Validate file' also works.", "warning")
        prof, key = self.ctx.profile(), f
        self.found.setText("Reading the dump… this can take some minutes for a large file.")

        def work():
            rm = self.ctx.restore(prof)
            ok, res, msg = rm.docker_mgr.resolve_profile_paths(prof)
            if not ok:
                raise ValueError(msg)
            ok, msg = rm.oracle_mgr.ensure_oracle_directory(res, "DPDUMP")
            if not ok:
                raise ValueError(msg)
            return rm.detect_dump_schemas(res, f)

        def show(s):
            if s:
                self.schemas[key] = s
            self._picked()
            if not s:
                self.found.setText("The schemas could not be read. Use 'Validate file' to see why.")
            elif then:
                then()
        self.run(work, show, lambda e: (self.found.setText(""), show_error(self, str(e))))

    def _validate(self):
        f = self._file()
        if not f or "," in f or not need_container(self):
            return
        prof = self.ctx.profile()

        def work(j):
            ok, _, msg = self.ctx.restore(prof).validate_dump_file(prof, f, j.log, lambda t, p: j.status(t), j.stop_event)
            j.log(msg)
            if not ok:
                raise JobFailed("The file is not a valid Data Pump dump, or could not be read. See the log.")
        self.panel.watch(self.ctx.jobs.submit(f"Validate {f}", "validation", work))

    def _sqlfile(self):
        f = self._file()
        if not f or not need_container(self):
            return
        if any(not n.lower().endswith(".dmp") for n in f.split(",")):
            return show_error(self, "Extract the .DMP file from the archive first.")
        prof = self.ctx.profile()

        def work(j):
            rm = self.ctx.restore(prof)
            j.status("Extracting the SQL of the dump (nothing is imported)")
            ok, res, msg = rm.docker_mgr.resolve_profile_paths(prof)
            ok2, msg2 = rm.oracle_mgr.ensure_oracle_directory(res, "DPDUMP") if ok else (False, msg)
            if not ok2:
                raise JobFailed(msg2)
            stem = f"DDL_{Path(f.split(',')[0]).stem}_{datetime.datetime.now():%H%M%S}"
            code, _ = rm.docker_mgr.run_datapump(res["container"], "impdp", res, rm.build_impdp_params(f, stem + ".LOG", {**self._options(), "sqlfile": stem + ".SQL"}), j.log, j.stop_event)
            if code not in (0, 5):
                raise JobFailed("The SQL could not be extracted. See the log.")
            j.log(f"Saved {Path(res['windows_dump_path']) / (stem + '.SQL')}")
        try:
            self._options()
        except ValueError as e:
            return show_error(self, str(e))
        self.panel.watch(self.ctx.jobs.submit(f"SQL of {f}", "validation", work))

    def _options(self):
        k, mode, names = self._action(), self.mode.currentData(), self.names.text().strip()
        o = {"mode": mode, "schemas": names if mode == "SCHEMA" else "", "tables": names if mode == "TABLES" else "", "content": self.content.currentData(),
             "remap_schema_old": self.s_old.text(), "remap_schema_new": self.s_new.text(), "remap_tbs_old": self.t_old.text(), "remap_tbs_new": self.t_new.text(),
             "table_exists_action": "" if k == "DROP" else k, "drop_schema_before_restore": k == "DROP", "disable_constraints": self.no_cons.isChecked(), "skip_statistics": self.no_stats.isChecked(),
             "parallel": self.parallel.value(), "include": self.include.text(), "exclude": self.exclude.text(), "remap_datafile": self.datafile.text(),
             "new_user_password": self.new_pwd.text(), "new_user_dba": self.dba.isChecked()}
        if mode == "SCHEMA" and not names:
            raise ValueError("Enter the schemas to restore.")
        if k == "DROP" and o["content"] == "DATA_ONLY":
            raise ValueError("Data only cannot be combined with dropping the schema: the tables would be gone.")
        if o["new_user_password"]:
            ora.oracle_password(o["new_user_password"])
        self.ctx.restore(self.ctx.profile()).build_impdp_params("CHECK.DMP", "CHECK.LOG", o)
        return o

    def _preview(self):
        def go():
            if self.remote:
                p = self.ctx.profile()
                return text_dialog(self, "Data Pump settings", f"DBMS_DATAPUMP on {p.get('host')}\nDIRECTORY={self.folder.currentData() or ''}\n"
                                   + remote_restore.describe(remote_restore.plan(self._options(), p.get("username", ""))), 640, 380)
            f, p = self._file(), self.ctx.profile()
            if f:
                f = re.sub(r"\.gz$", "", f)
                params = self.ctx.restore(p).build_impdp_params(f if f.lower().endswith(".dmp") else f + ".dmp", "RESTORE_<date>.LOG".replace("<", "").replace(">", ""), self._options())
                text_dialog(self, "Data Pump parameters", f"docker exec -i {p.get('container')} impdp parfile=<sent privately>\n\nUSERID={p.get('username')}/********@{p.get('service')}\n" + "\n".join(params), 640, 380)
        self.guard(go)

    def _start(self):
        if self.remote:
            return self._start_remote()
        f = self._file()
        if not f or not need_container(self):
            return
        try:
            o = self._options()
        except ValueError as e:
            return show_error(self, str(e), "Check the options")
        plain = all(n.lower().endswith(".dmp") for n in f.split(","))
        if plain and f not in self.schemas:
            return self._detect(self._start)
        found = self.schemas.get(f)
        remap = dict(p.split(":") for p in self.ctx.restore(self.ctx.profile()).sanitize_remap_schema(o["remap_schema_old"], o["remap_schema_new"]).split(",") if p)
        wanted = [s.strip().upper() for s in o["schemas"].split(",") if s.strip()] or list(remap) or found or []
        if found and (missing := [s for s in wanted if s not in found]):
            return show_error(self, f"{', '.join(missing)} is not in this dump. It contains: {', '.join(found)}.", "Schema not in the dump")
        targets, prof, name = [remap.get(s, s) for s in wanted], self.ctx.profile(), self.ctx.active_name
        k, where = self._action(), f"Target: '{name}' ({prof.get('environment', 'Local')})\nSchemas written to: {', '.join(targets) or 'read from the dump when the restore starts'}"
        if not self.allow_change("Restore"):
            return
        if k == "DROP":
            if not targets:
                return show_error(self, "The schemas in a compressed dump are not known yet. Enter the schema name under 'Schemas', or extract the .DMP file first.")
            if not confirm_typed(self, "Drop schema and restore", f"{where}\n\nEverything in {', '.join(targets)} is permanently deleted before the import. If the import then fails, the old data is gone. "
                                 "Make a backup of the current schema first.", targets[0], "Drop and restore"):
                return
        elif not confirm(self, "Start this restore?", f"{f}\n{where}\n\nExisting tables: {self.actions_[k].text()}\n{self.danger.text()}", "Start restore", k in ("TRUNCATE", "REPLACE")):
            return
        o["dump_schemas"] = found

        def work(j):
            ok, msg = self.ctx.restore(prof).execute_restore(prof, f, o, j.log, lambda t, p: j.status(t), j.stop_event, name)
            if not ok:
                raise JobFailed(msg)
            j.log(msg)
            # ORA-31684 for USER is expected: the target user is created before the import
            if [x for x in j.lines if re.match(r"\s*ORA-\d{5}", x) and not re.match(r"\s*ORA-31684: Object type USER", x)]:
                j.warn("The import finished with errors. Press 'Explain errors' in Job History to see what they mean.")
            j.status("Checking the restored schemas")
            for t in targets:
                try:
                    with ora.session(prof) as s:
                        n = ora.object_counts(s, t)
                        bad = s.value("SELECT COUNT(*) FROM all_objects WHERE owner=:o AND status='INVALID'", o=t)
                    j.log(f"{t}: {n.get('TABLE', 0)} tables, {sum(n.values())} objects, {bad} invalid")
                    if bad:
                        j.warn(f"{t} has {bad} invalid object(s).")
                except ora.OracleError as e:
                    j.warn(f"Could not check {t}: {e}")
        self.panel.watch(self.ctx.jobs.submit(f"Restore {f} ({name})", "restore", work, meta={"profile": name}))

    def _copy_in(self):
        if self.remote:   # no copy needed: the file is uploaded from where it is
            for p in QFileDialog.getOpenFileNames(self, "Choose dump files", "", "Dump files (*.dmp *.gz *.zip)")[0]:
                self.extra += [f for f in dumpfiles.scan({str(Path(p).parent): ""}) if Path(f["path"]) == Path(p)]
            return self.on_show()
        folder = self.ctx.profile().get("windows_dump_path")
        if not folder:
            return show_error(self, "Set the dump folder of this connection first ('Detect folder' in Connections).")
        p = QFileDialog.getOpenFileName(self, "Choose a dump file", "", "Dump files (*.dmp *.gz *.zip);;All files (*)")[0]
        if p:
            self.panel.watch(self.ctx.jobs.submit(f"Copy {Path(p).name}", "file transfer", lambda j: j.log(
                f"Copied to {dumpfiles.copy(p, folder, lambda x: setattr(j, 'progress', x), j.stop_event)}"), heavy=False, on_done=None))
            self.panel.finished.connect(lambda _: self.on_show(), Qt.SingleShotConnection)

    def _drop(self):
        prof = self.ctx.profile()
        if not need_container(self) or not self.allow_change("Drop schema"):
            return
        n = ask_text(self, "Drop a schema", "Schema to delete with everything in it:", "", "Continue", lambda x: ora.ident(x, "schema name"))
        if n and confirm_typed(self, "Drop schema and all its data", f"{n.upper()} on '{self.ctx.active_name}' is permanently deleted. Its open sessions are ended.", n.upper(), "Drop schema"):
            self.run(lambda: self.ctx.restore(prof).oracle_mgr.drop_schema_cascade(prof, n), lambda r: toast(self, r[1], "success" if r[0] else "error"))


class DumpsPage(Page):
    title, subtitle = "Dump Files", "Dump, log and SQL files in the dump folders of your connections"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("Add folder…", self._add_folder, icon_name="folder")
        self.table = DataTable([("File", "name"), ("Kind", "kind"), ("Size", "size", format_bytes), ("Modified", "modified"), ("Connection", "profile"), ("Folder", "folder")],
                               empty="No files found. Set a dump folder in Connections, or add a folder.")
        self.table.menu_builder = lambda m, r: [m.addAction(n, f) for n, f in (("Restore…", self._restore), ("View log", self._view), ("Open folder", self._open), ("Rename…", self._rename),
                                                                               ("Copy to…", self._copy), ("Move to…", lambda: self._copy(True)), ("Checksum (SHA-256)", self._sum), ("Delete…", self._delete))]
        self.table.activated.connect(lambda r: self._view() if r["kind"] in ("LOG", "SQL") else self._restore())
        self.kind = combo([("All files", ""), ("Dumps", "Dump"), ("Logs", "LOG"), ("SQL", "SQL")])
        self.kind.currentIndexChanged.connect(lambda _: self._fill())
        self.table.bar.insertWidget(1, self.kind)
        self.total = label("", "muted")
        self.table.bar.addWidget(self.total)
        self.add(self.table, 2)
        restore, view, folder = button("Restore…", self._restore, "primary", "restore"), button("View log", self._view, icon_name="log"), button("Open folder", self._open, icon_name="folder")
        self.table.tools(restore, view, folder)
        self.table.more(button("Rename…", self._rename), button("Copy to…", self._copy), button("Move to…", lambda: self._copy(True)), button("Checksum", self._sum), button("Delete…", self._delete, "danger"))
        self.table.needs(restore, when=lambda r: r["kind"].startswith("Dump")), self.table.needs(view, when=lambda r: r["kind"] in ("LOG", "SQL")), self.table.needs(folder)
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(lambda _: self.refresh())
        self.add(self.panel, 1)
        self.rows = []

    def on_show(self, **kw):
        self.refresh()

    def refresh(self):
        folders = {f: "" for f in self.ctx.settings["dump_folders"]}
        folders.update({p["windows_dump_path"]: n for n, p in self.ctx.config.get_all_profiles().items() if p.get("windows_dump_path")})
        self.run(lambda: dumpfiles.scan(folders), self._fill)

    def _fill(self, rows=None):
        self.rows = self.rows if rows is None else rows
        k = self.kind.currentData()
        shown = [r for r in self.rows if r["kind"].startswith(k)]
        self.table.set_rows(shown)
        self.total.setText(f"{len(shown)} files, {format_bytes(sum(r['size'] for r in shown))}")

    def _pick(self):
        return self.need(self.table, "a file")

    def _add_folder(self):
        p = QFileDialog.getExistingDirectory(self, "Folder with dump files")
        if p:
            self.ctx.settings.set("dump_folders", sorted(set(self.ctx.settings["dump_folders"]) | {str(Path(p))}))
            self.refresh()

    def _restore(self):
        r = self._pick()
        if not r:
            return
        if not r["kind"].startswith("Dump"):
            return toast(self, "This is not a dump file.", "warning")
        here = self.ctx.profile().get("windows_dump_path", "")
        if not here or Path(here).resolve() != Path(r["folder"]).resolve():
            if r["profile"]:
                return show_info(self, f"This file belongs to '{r['profile']}'. Make that connection active, or copy the file to the active connection's dump folder:\n{here or '(not set)'}")
            return show_info(self, f"Copy this file to the active connection's dump folder first:\n{here or '(not set)'}")
        self.win.go("restore", file=r["name"])

    def _view(self):
        r = self._pick()
        if r and r["kind"] in ("LOG", "SQL"):
            self.run(lambda: dumpfiles.tail(r["path"]), lambda t: text_dialog(self, r["name"], t))
        elif r:
            toast(self, "Dump files are binary. Use 'Read contents' on the Restore page.", "warning")

    def _open(self):
        r = self._pick()
        if r:
            self.guard(open_folder, r["folder"])

    def _rename(self):
        r = self._pick()
        new = r and ask_text(self, "Rename file", "New name", r["name"], "Rename")
        if new:
            self.guard(dumpfiles.rename, r["path"], new)
            self.refresh()

    def _copy(self, move=False):
        r = self._pick()
        p = r and QFileDialog.getExistingDirectory(self, "Choose the target folder")
        if p:
            self.panel.watch(self.ctx.jobs.submit(f"{'Move' if move else 'Copy'} {r['name']}", "file transfer",
                                                  lambda j: (j.status("Copying"), j.log(f"Saved {dumpfiles.copy(r['path'], p, lambda x: setattr(j, 'progress', x), j.stop_event, move)}")), heavy=False))

    def _sum(self):
        r = self._pick()
        if r:
            self.panel.watch(self.ctx.jobs.submit(f"Checksum {r['name']}", "checksum", lambda j: (j.status("Reading the file"), j.log(
                f"SHA-256  {dumpfiles.checksum(r['path'], lambda x: setattr(j, 'progress', x), j.stop_event)}  {r['name']}")), heavy=False))

    def _delete(self):
        r = self._pick()
        if r and confirm(self, "Delete file?", f"{r['path']}\n{format_bytes(r['size'])}\n\nThe file is permanently deleted, not moved to the Recycle Bin.", "Delete file", True):
            self.guard(Path(r["path"]).unlink)
            self.refresh()


class MigrationPage(Page):
    title, subtitle = "Schema Migration", "Copy schemas to another database, then compare every table"

    def build(self):
        split = QSplitter()
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(14)
        c = Card("Databases")
        self.src, self.dst = combo([]), combo([])
        self.src.currentTextChanged.connect(lambda _: (self.list.set_rows([]), self._changed()))
        self.dst.currentTextChanged.connect(lambda _: self._changed())
        c.add(form(("From", self.src), ("To", self.dst)))
        v.addWidget(c)
        d = Card("Schemas")
        self.list = DataTable([("Schema", "username"), ("Created", "created", str)], multi=True, empty="Press 'List schemas'.")
        self.list.selected.connect(self._changed)
        self.list.setMinimumHeight(190)
        d.add(row(button("List schemas", self._load))), d.add(self.list)
        self.map, self.pwd = QLineEdit(), PasswordEdit()
        self.map.setPlaceholderText("Keep the same names. Example: HR:HR_TEST, SALES:SALES_TEST")
        self.map.textChanged.connect(lambda _: self._changed())
        d.add(form(("New names", self.map), ("Password for new schemas", self.pwd)))
        v.addWidget(d)
        self.start = button("Start migration", self._start, "primary", "migrate")
        v.addLayout(row(button("Check compatibility", self._check, icon_name="check"), self.start))
        v.addWidget(label("The source is only read. Existing target tables are never overwritten. Both databases must run in containers on this computer: remote databases are not supported yet.", "muted", True))
        v.addStretch(1)
        split.addWidget(scroll(inner))
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)
        self.checks = DataTable([("Check", "t"), ("Result", "s"), ("Details", "d")], search=False, status_keys=["s"], empty="Choose schemas, then press 'Check compatibility'.")
        rv.addWidget(self.checks, 1)
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(self._done)
        rv.addWidget(self.panel, 1)
        self.report = button("Save report…", self._save)
        self.report.hide()
        rv.addWidget(self.report)
        split.addWidget(right)
        split.setSizes([540, 560])
        self.add(split, 1)
        self.start.setEnabled(False)

    def on_show(self, **kw):
        names = list(self.ctx.config.get_all_profiles())
        for c in (self.src, self.dst):
            old = c.currentText()
            c.blockSignals(True)
            c.clear(), c.addItems(names)
            c.setCurrentText(old if old in names else self.ctx.active_name)
            c.blockSignals(False)

    def _changed(self):
        self.start.setEnabled(False)

    def _load(self):
        prof = self.ctx.profile(self.src.currentText())

        def work():
            with ora.session(prof) as s:
                return ora.schemas(s)
        self.run(work, self.list.set_rows)

    def _input(self):
        names = [r["username"] for r in self.list.selection()]
        if not names:
            raise ValueError("Select at least one schema in the list.")
        text = self.map.text().strip()
        pairs = dict(p.split(":") for p in self.ctx.restore(self.ctx.profile()).sanitize_remap_schema(text).split(",")) if text else {}
        return names, pairs

    def _check(self):
        def go():
            names, pairs = self._input()
            a, b = self.ctx.profile(self.src.currentText()), self.ctx.profile(self.dst.currentText())

            def show(r):
                self.checks.set_rows([{"t": t, "s": s, "d": d} for t, s, d in r["checks"]])
                self.start.setEnabled(all(c[1] != "fail" for c in r["checks"]))
            self.run(lambda: migration.precheck(a, b, names, pairs), show)
        self.guard(go)

    def _start(self):
        def go():
            names, pairs = self._input()
            a, b, pwd = self.src.currentText(), self.dst.currentText(), self.pwd.text()
            if pwd:
                ora.oracle_password(pwd)
            if not self.allow_change("Migrate schemas into this database", b) or not confirm(
                    self, "Start migration?", f"{', '.join(f'{n} → {pairs.get(n, n)}' for n in names)}\nFrom '{a}' to '{b}'.", "Start migration"):
                return
            self.report.hide()
            self.panel.watch(self.ctx.jobs.submit(f"Migrate {', '.join(names)}: {a} → {b}", "migration", lambda j: migration.migrate(j, self.ctx, a, b, names, pairs, pwd)))
        self.guard(go)

    def _done(self, job):
        self.report.setVisible(bool(job.result))

    def _save(self):
        p = QFileDialog.getSaveFileName(self, "Save report", "migration-report.md", "Markdown (*.md)")[0]
        if p:
            self.guard(Path(p).write_text, migration.report_markdown(self.src.currentText(), self.dst.currentText(), self.panel.job.result), "utf-8")


class SchedulerPage(Page):
    title, subtitle = "Schedules", "Back up automatically with Windows Task Scheduler"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("New schedule", lambda: self._edit(None), "primary", "add")
        self.add(label(scheduler.EXPLANATION, "muted", True))
        self.table = DataTable([("Name", "name"), ("Connection", "profile"), ("When", "when"), ("Next run", "next"), ("Last run", "last_run", when), ("Last result", "last_result"), ("Keep", "keep", lambda v: f"newest {v}" if v else "all"),
                                ("Windows task", "task")], status_keys=["last_result", "task"], empty="No schedules. Create one to back up automatically.")
        self.table.activated.connect(self._edit)
        run, edit = button("Run now", self._run, icon_name="play"), button("Edit…", lambda: self._edit(self.table.current()))
        onoff, past, drop = button("Turn on or off", self._toggle), button("History", lambda: self.win.go("jobs", search="scheduled")), button("Delete…", self._delete, "danger")
        self.table.tools(past, run, edit, onoff, drop), self.table.needs(run, edit, onoff, drop)
        self.table.more(button("Repair Windows task", self._repair, tip="Creates the task again, for this copy of the application"), when=lambda r: r["task"] not in ("ok", "off", "Unknown"))
        self.add(self.table, 1)
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(lambda _: self.refresh())
        self.add(self.panel, 1)

    def on_show(self, **kw):
        self.refresh()

    def refresh(self):
        def work():
            rows = []
            try:
                tasks = scheduler.os_tasks()
            except OSError:
                tasks = None
            for s in self.ctx.store.schedules():
                r = dict(s)
                unit = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month"}[s["frequency"]]
                r["when"] = (f"Every {unit}" if s["every"] == 1 or unit == "month" else f"Every {s['every']} {unit}s") + (f" on {', '.join(s['days'])}" if unit == "week" else f", day {s['day_of_month']}" if unit == "month" else "") + f" at {s['time']}"
                task, at = (tasks or {}).get(s["id"]), scheduler.next_run(s)
                r["task"] = "Unknown" if tasks is None else scheduler.task_state(s, task)
                real = task and r["task"] == "ok" and task["next"]
                r["next"] = "Off" if not s["enabled"] else task["next"][:16].replace("T", " ") if real else f"about {at:%Y-%m-%d %H:%M}" if at else "-"
                rows.append(r)
            return rows
        self.run(work, self.table.set_rows)

    def _edit(self, old):
        s = scheduler.new_schedule(profile=self.ctx.active_name) if old is None else self.ctx.store.schedule(old["id"])
        if s is None:
            return
        name, prof = QLineEdit(s["name"]), combo(list(self.ctx.config.get_all_profiles()))
        prof.setCurrentText(s["profile"])
        freq, time_ = combo([("Daily", "DAILY"), ("Weekly", "WEEKLY"), ("Monthly", "MONTHLY")], s["frequency"]), QTimeEdit(QTime.fromString(s["time"], "HH:mm"))
        time_.setDisplayFormat("HH:mm")
        start = QDateEdit(QDate.fromString(str(scheduler.start_date(s)), "yyyy-MM-dd"))
        start.setDisplayFormat("yyyy-MM-dd")
        every, dom, keep, retries = (QSpinBox() for _ in range(4))
        every.setRange(1, 365), dom.setRange(1, 28), keep.setRange(0, 999), retries.setRange(0, 5)
        every.setValue(s["every"]), dom.setValue(s["day_of_month"]), keep.setValue(s["keep"]), retries.setValue(s["retries"])
        keep.setSpecialValueText("Keep all backups")
        days = {d: QCheckBox(d.title()) for d in scheduler.DAYS}
        for d, b in days.items():
            b.setChecked(d in s["days"])
        typ, target, comp = combo([("Full database", "FULL"), ("Schemas", "SCHEMA"), ("Tables", "TABLES")], s["backup_type"]), QLineEdit(s["target"]), combo(COMPRESS[:3], s["compress"])

        def collect():
            out = {**s, "name": name.text().strip(), "profile": prof.currentText(), "frequency": freq.currentData(), "every": every.value(), "time": time_.time().toString("HH:mm"), "start": start.date().toString("yyyy-MM-dd"), "day_of_month": dom.value(),
                   "days": [d for d, b in days.items() if b.isChecked()], "backup_type": typ.currentData(), "target": target.text(), "compress": comp.currentData(), "keep": keep.value(), "retries": retries.value()}
            scheduler.validate(out)
            BackupManager.build_expdp_params("A.DMP", "A.LOG", out["backup_type"], out["target"])
            if not self.ctx.profile(out["profile"]).get("container"):
                raise ValueError("This connection has no Docker container, so it cannot be backed up from here.")
            return out
        d = Dialog(self, "Backup schedule", "Save schedule", check=lambda: (collect(), None)[1], width=600)
        d.body.addLayout(form(("Name", name), ("Connection", prof), ("Repeat", freq), ("Every (days or weeks)", every), ("Days of the week", row(*days.values())), ("Day of the month", dom), ("Time", time_), ("Start on", start),
                              ("Back up", typ), ("Schemas or tables", target), ("Compression", comp), ("Keep the newest", keep), ("Retries after a failure", retries)))
        d.body.addWidget(label(scheduler.EXPLANATION, "muted", True))
        if not d.exec():
            return
        new = collect()
        if new["keep"]:
            folder = self.ctx.profile(new["profile"]).get("windows_dump_path", "")
            try:
                gone = scheduler.retention_candidates(new, folder)
            except OSError:
                gone = []
            text = f"After each successful run, only the newest {new['keep']} backups made by this schedule are kept. Older ones are permanently deleted. Other files are never touched.\n\n"
            text += ("The next run would delete:\n" + "\n".join(f"  {f.name}" for f in gone[:15])) if gone else "With the files there are now, nothing would be deleted."
            if not confirm(self, "Automatic cleanup", text, "Turn on cleanup", bool(gone)):
                return
        self.run(lambda: (scheduler.register(new), self.ctx.store.save_schedule(new)), lambda _: (toast(self, "Schedule saved in Windows Task Scheduler.", "success"), self.refresh()))

    def _toggle(self):
        r = self.need(self.table, "a schedule")
        if r:
            s = self.ctx.store.schedule(r["id"])
            s["enabled"] = not s["enabled"]
            self.run(lambda: (scheduler.register(s), self.ctx.store.save_schedule(s)), lambda _: self.refresh())

    def _repair(self):
        r = self.need(self.table, "a schedule")
        if r:
            s = self.ctx.store.schedule(r["id"])
            self.run(lambda: scheduler.register(s), lambda _: (toast(self, "The Windows task was created again.", "success"), self.refresh()))

    def _run(self):
        r = self.need(self.table, "a schedule")
        if r:
            self.panel.watch(self.ctx.jobs.submit(f"Scheduled backup: {r['name']}", "scheduled backup", lambda j: scheduler.run(j, self.ctx, r["id"], manual=True), meta={"profile": r["profile"]}))

    def _delete(self):
        r = self.need(self.table, "a schedule")
        if r and confirm(self, "Delete schedule?", f"'{r['name']}' stops running. Its backups are kept.", "Delete", True):
            self.run(lambda: (scheduler.unregister(r["id"]), self.ctx.store.delete_schedule(r["id"])), lambda _: self.refresh())


class JobsPage(Page):
    title, subtitle = "Job History", "Running and finished work"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.table = DataTable([("Job", "name"), ("Kind", "kind"), ("State", "state"), ("Current step", "operation"), ("Started", "started", when), ("Ended", "ended", when), ("Duration", "duration", lambda s: f"{int(s) // 60}:{int(s) % 60:02d}" if s is not None else ""),
                                ("Error", "error")], status_keys=["state"], empty="No jobs yet.")
        self.table.selected.connect(self._log)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.table)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 6, 0, 0)
        self.view, self.live = LogView(), JobPanel(self.ctx)
        self.live.finished.connect(lambda _: self.refresh())
        why, copy = button("Explain errors", self._explain, icon_name="alert"), button("Copy log", lambda: QApplication.clipboard().setText(self.view.toPlainText()))
        self.table.needs(why, copy)
        self.view.setPlaceholderText("Select a job to read its log.")
        v.addLayout(row(label("Log", "heading"), None, why, copy, stretch=False))
        v.addWidget(self.view, 1), v.addWidget(self.live, 1)
        split.addWidget(box)
        split.setSizes([330, 300])
        self.add(split, 1)
        self.shown = ""

    def on_show(self, job="", search="", **kw):
        if search:
            self.table.filter.setText(search)
        self.refresh()
        for i in range(self.table.table.rowCount()):
            if job and self.table._row_data(i)["id"] == job:
                self.table.table.selectRow(i)

    def refresh(self):
        import time
        rows = self.ctx.store.jobs()
        for r in rows:
            live = self.ctx.jobs.get(r["id"])
            if live:
                r.update(state=live.state, operation=live.operation, error=live.error, ended=live.ended)
            r["duration"] = (r["ended"] or time.time()) - r["started"]
        self.table.set_rows(rows)

    def _log(self):
        r = self.table.current()
        if not r:
            return
        live = self.ctx.jobs.get(r["id"])
        if live and live.active:
            self.view.hide()
            if self.live.job is not live:
                self.live.watch(live)
            self.live.show()
        else:
            self.live.hide(), self.view.show()
            self.view.setPlainText(self.ctx.store.job_log(r["id"]) or "No log.")

    def _explain(self):
        self.win.go("diagnostics", text=self.view.toPlainText() if self.view.isVisible() else self.live.log.toPlainText())
