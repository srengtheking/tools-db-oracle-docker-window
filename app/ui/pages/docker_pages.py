"""Containers, images, volumes, networks, engine and resource monitor."""

import json
import os
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QMenu, QWidget

from app import system
from app.core.jobs import JobFailed
from app.security.validate import container_name, image_ref
from app.services.container_spec import ARCH_NAMES, GB, ContainerSpec, compose_yaml, is_secret
from app.services.docker_service import local_time, DockerError, summary
from app.ui.theme import dress, tint
from app.ui.widgets import (Card, DataTable, Dialog, JobPanel, LineChart, Section, LogView, Page, ask_text, button, combo, confirm, confirm_typed,
                            form, label, open_folder, row, show_error, show_info, text_dialog, toast)
from app.utils import format_bytes

STORAGE_TEXT = {"container": "Inside the container!", "volume": "Docker volume", "folder": system.words("Windows folder"), "": ""}


def spec_from_container(c: dict) -> ContainerSpec:
    """The part of an existing container that the wizard can reproduce."""
    env, lab = c["env"], c["labels"]
    spec = ContainerSpec(image=c["image"], name=c["name"] + "-copy", version=c["oracle"],
                         sid=env.get("ORACLE_SID") or lab.get("tufu.oracle.sid") or "ORCLCDB",
                         pdb=env.get("ORACLE_PDB") or lab.get("tufu.oracle.pdb") or "ORCLPDB1",
                         charset=env.get("ORACLE_CHARACTERSET", "AL32UTF8"), memory=c["memory_limit"], cpus=c["cpus"],
                         restart=c["restart"] or "no")
    ports = {p[2]: p[1] for p in c["ports"]}
    spec.host_port = ports.get(1521, 1521)
    for m in c["mounts"]:
        if "dump" in m["target"].lower() and m["type"] == "bind":
            # A mount inside the data folder makes a new database fail on some images, so it goes next to it
            spec.dump_folder = m["source"]
    return spec


def windows_folders(c: dict) -> list:
    """Folders of this computer that are mapped into the container."""
    return [x["source"] for x in c.get("mounts") or () if x["type"] == "bind" and system.current.is_folder(x["source"])]


class ContainersPage(Page):
    title, subtitle = "Containers", "Every container on this computer, Oracle first"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("Create Container", lambda: self.win.go("create"), "primary", "add")
        self.table = DataTable([("Name", "name"), ("Status", "status"), ("Health", "health"), ("Oracle", "oracle"), ("Image", "image"),
                                ("Ports", "ports_text"), ("CPU", "cpu"), ("Memory", "mem"), ("Database files", "storage_text")],
                               status_keys=["status", "health"], empty="No containers. Create an Oracle container to begin.")
        self.table.menu_builder = self._menu
        self.table.activated.connect(self.logs)
        self.table.selected.connect(self._details)
        self.others = QCheckBox("Show other containers")
        self.others.toggled.connect(lambda _: self._fill())
        self.table.bar.insertWidget(1, self.others)
        self.warn = label("", "warning", True)
        self.warn.hide()
        self.add(self.warn)
        start, stop, again = (button("Start", lambda: self._do("start"), icon_name="play"), button("Stop", lambda: self._do("stop"), icon_name="stop"),
                              button("Restart", lambda: self._do("restart"), icon_name="refresh"))
        logs = button("Logs", self.logs, icon_name="log")
        self.table.tools(start, stop, again, logs)
        self.table.needs(start, when=lambda c: c["status"] not in ("running", "paused"))
        self.table.needs(stop, again, when=lambda c: c["status"] == "running")
        self.table.needs(logs)
        now = self.table.current
        up, oracle = (lambda c: c["status"] == "running"), (lambda c: bool(c["oracle"]))
        self.table.more(button("Test Oracle", self.test), button("SQL*Plus", self.sqlplus), when=lambda c: up(c) and oracle(c))
        self.table.more(button("Terminal", self.terminal), button("Pause", lambda: self._do("pause")), when=up)
        self.table.more(button("Resume", lambda: self._do("unpause")), when=lambda c: c["status"] == "paused")
        self.table.more(button("Open mapped folder", self.open_mapped), when=lambda c: bool(windows_folders(c)))
        self.table.more(button("Save as connection", lambda: self._profile(now())), when=oracle)
        self.table.more(button("Inspect", lambda: self._inspect(now())), button("Limits…", lambda: self._edit(now())), button("Ports and folders…", lambda: self._recreate_plan(now())),
                        button("Duplicate…", lambda: self.win.go("create", spec=spec_from_container(now()))), button("Export…", lambda: self._export(now())),
                        button("Rename…", lambda: self._rename(now())), button("Remove…", lambda: self._remove(now()), "danger"))
        self.add(self.table, 1)
        self.info = self.add(label("", "muted", True))
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.hide()
        self.rows = []

    def on_show(self, **kw):
        self.refresh()

    def refresh(self):
        def work():
            rows = self.ctx.docker.containers()
            try:
                stats = self.ctx.docker.stats() if any(r["status"] == "running" for r in rows) else {}
            except DockerError:
                stats = {}
            for r in rows:
                st = stats.get(r["name"], {})
                r["cpu"] = f"{st['cpu']:.1f}%" if st else ""
                r["mem"] = f"{format_bytes(st['mem'])} / {format_bytes(st['mem_limit'])}" if st else ""
                r["storage_text"] = STORAGE_TEXT[r["storage"]]
                r["started"] = local_time(r["started"]) if r["status"] == "running" else ""
            return rows
        self.run(work, self._fill)

    def _fill(self, rows=None):
        self.rows = self.rows if rows is None else rows
        first = rows is not None and not self.table.data
        others = sum(not r["oracle"] for r in self.rows)
        self.others.setText(f"Show other containers ({others})")
        self.others.setVisible(bool(others))
        self.table.set_rows([r for r in self.rows if r["oracle"] or self.others.isChecked()])
        if first and not self.table.current():   # start with the container of the active connection
            mine = self.ctx.profile().get("container")
            for i in range(self.table.table.rowCount()):
                if self.table._row_data(i)["name"] == mine:
                    self.table.table.selectRow(i)
        # A container that never started has no database in it yet
        risky = [r["name"] for r in self.rows if r["storage"] == "container" and r["status"] != "created"]
        self.warn.setText(f"⚠  The database of {', '.join(risky)} is stored inside the container: removing the container deletes it. Make a full backup, "
                          "then move it to a container with a volume.")
        self.warn.setVisible(bool(risky))
        self._details()

    def _details(self):
        c = self.table.current()
        self.info.setVisible(bool(c))
        if c:
            self.info.setText("     ".join(f"{k}: {v}" for k, v in (("Folders and volumes", c["mounts_text"] or "none"), ("Network", c["networks"]), ("Started", c["started"]), ("ID", c["id"])) if v))

    def open_mapped(self):
        folders = windows_folders(self.table.current() or {"mounts": []})
        if len(folders) == 1:
            return self.guard(open_folder, folders[0])
        m = QMenu(self)     # several folders: ask which one
        m.setAttribute(Qt.WA_DeleteOnClose)
        for f in folders:
            m.addAction(f, lambda f=f: self.guard(open_folder, f))
        dress(m)
        m.popup(QCursor.pos())

    def _menu(self, m: QMenu, c: dict):
        run = c["status"] == "running"
        m.addAction("Start", lambda: self._do("start")).setEnabled(not run and c["status"] != "paused")
        m.addAction("Stop", lambda: self._do("stop")).setEnabled(run)
        m.addAction("Restart", lambda: self._do("restart")).setEnabled(run)
        m.addAction("Pause", lambda: self._do("pause")).setEnabled(run)
        m.addAction("Resume", lambda: self._do("unpause")).setEnabled(c["status"] == "paused")
        m.addSeparator()
        m.addAction("View live logs", self.logs)
        m.addAction("Open terminal", self.terminal).setEnabled(run)
        m.addAction("Test Oracle", self.test).setEnabled(run and bool(c["oracle"]))
        m.addAction("Open SQL*Plus", self.sqlplus).setEnabled(run and bool(c["oracle"]))
        m.addAction("Inspect", lambda: self._inspect(c))
        for f in windows_folders(c):
            m.addAction(f"Open {f}", lambda f=f: self.guard(open_folder, f))
        m.addSeparator()
        m.addAction("Save as connection profile", lambda: self._profile(c)).setEnabled(bool(c["oracle"]))
        m.addAction("Export configuration…", lambda: self._export(c))
        m.addAction("Duplicate configuration…", lambda: self.win.go("create", spec=spec_from_container(c)))
        m.addAction("Edit limits and restart policy…", lambda: self._edit(c))
        m.addAction("Change ports, folders or image…", lambda: self._recreate_plan(c))
        m.addAction("Rename…", lambda: self._rename(c))
        m.addAction("Remove…", lambda: self._remove(c))

    def _do(self, action):
        c = self.need(self.table, "a container")
        if not c:
            return
        if action in ("stop", "restart", "pause") and c["oracle"] and not confirm(
                self, f"{action.title()} {c['name']}?", "Programs connected to this database will lose their connection. "
                "Oracle is shut down cleanly.", action.title()):
            return
        toast(self, f"{action.title()}: {c['name']}…")
        self.run(lambda: self.ctx.docker.container_action(action, c["name"]),
                 lambda _: (toast(self, f"{c['name']}: {action} done.", "success"), self.refresh()),
                 lambda e: (toast(self, str(e), "error"), self.refresh()))

    def logs(self, *_):
        c = self.need(self.table, "a container")
        if c:
            LogWindow(self, c["name"])

    def _console(self, name, *command):
        system.current.console([shutil.which(self.ctx.docker.docker_path) or self.ctx.docker.docker_path, "exec", "-it", container_name(name), *command])

    def terminal(self):
        c = self.need(self.table, "a container")
        if c:
            self.guard(self._console, c["name"], "bash")

    def sqlplus(self):
        c = self.need(self.table, "an Oracle container")
        if c:
            self.guard(self._console, c["name"], "bash", "-lc", self.ctx.docker.SYSDBA_SCRIPT.replace("sqlplus -s", "sqlplus"))

    def test(self):
        c = self.need(self.table, "an Oracle container")
        if not c:
            return
        from app.services.provision import database_state

        def show(s):
            if s["status"]:
                pdbs = "\n".join(f"  {k}: {v}" for k, v in s["pdbs"].items())
                show_info(self, f"Oracle {s['version']}\nInstance: {s['status']}\nDatabase {s['name']}: {s['open_mode']}\n"
                                f"Character set: {s['charset']}\nPluggable databases:\n{pdbs or '  none'}", c["name"])
            else:
                show_error(self, s["raw"] or "The database did not answer.", c["name"])
        self.run(lambda: database_state(self.ctx.docker, c["name"]), show)

    def _inspect(self, c):
        def work():
            d = self.ctx.docker.inspect("container", c["name"])
            d["Config"]["Env"] = [e.split("=")[0] + "=********" if is_secret(e.split("=")[0]) else e for e in d["Config"].get("Env") or []]
            return json.dumps(d, indent=2, ensure_ascii=False)
        self.run(work, lambda text: text_dialog(self, f"Inspect {c['name']}", text))

    def _profile(self, c):
        spec = spec_from_container(c)
        dump = next((m for m in c["mounts"] if m["type"] == "bind" and "dump" in m["target"].lower()), {})
        self.win.go("connections", new={"container": c["name"], "host": "localhost", "port": spec.host_port, "service": spec.pdb,
                                        "username": "system", "password": "", "oracle_version": c["oracle"], "environment": "Local",
                                        "windows_dump_path": dump.get("source", ""), "container_dump_path": dump.get("target", ""), "docker_path": "docker"},
                    name=c["name"])

    def _export(self, c):
        safe = {k: v for k, v in c.items() if k != "env"}
        safe["environment"] = {k: "" if is_secret(k) else v for k, v in c["env"].items()}
        p = QFileDialog.getSaveFileName(self, "Export configuration", f"{c['name']}.json", "JSON (*.json);;Docker Compose (*.yml)")[0]
        if p:
            text = compose_yaml(spec_from_container(c)) if p.endswith((".yml", ".yaml")) else json.dumps(safe, indent=2, ensure_ascii=False)
            self.guard(Path(p).write_text, text, "utf-8")
            toast(self, f"Saved {p}. Passwords are not included.", "success")

    def _edit(self, c):
        mem, cpu = QDoubleSpinBox(), QDoubleSpinBox()
        mem.setRange(0, 256), mem.setSuffix(" GB"), mem.setSpecialValueText("No change"), mem.setValue(c["memory_limit"] / GB)
        cpu.setRange(0, 128), cpu.setSpecialValueText("No change"), cpu.setValue(c["cpus"])
        restart = combo(["no", "always", "unless-stopped", "on-failure"], c["restart"] or "no")
        d = Dialog(self, f"Edit {c['name']}", "Apply")
        d.body.addLayout(form(("Memory limit", mem), ("CPU limit", cpu), ("Restart policy", restart)))
        d.body.addWidget(label("These settings change without recreating the container.", "muted", True))
        if d.exec():
            m = int(mem.value() * GB)
            if c["oracle"] and m and m < 2 * GB:
                return show_error(self, "Oracle needs at least 2 GB of memory.")
            self.run(lambda: self.ctx.docker.update_container(c["name"], m, cpu.value(), restart.currentText()),
                     lambda _: (toast(self, "Settings applied.", "success"), self.refresh()))

    def _recreate_plan(self, c):
        safe = {"volume": "The database is on a Docker volume. A new container can reuse it.",
                "folder": system.words("The database is in a Windows folder. A new container can reuse it."),
                "container": "The database is INSIDE this container. A new container cannot see it: you must back up and restore."}.get(c["storage"], "")
        steps = ("1. Make a full backup now.\n2. Stop the old container. Keep it.\n3. Create a new container in the wizard with another name"
                 + (" and a new, empty volume.\n4. Restore the backup into the new database."
                    if c["storage"] == "container" else ", choosing 'Reuse an existing database' and the same storage.\n"
                    "   The old container must be removed first (its volume or folder stays), because two containers cannot share database files.\n"
                    "4. Test the connection.")
                 + "\n5. Remove the old container only when the new one works.")
        if confirm(self, "This change needs a new container", f"Docker cannot change ports, folders or the image of an existing container.\n\n{safe}\n\n"
                   f"{steps}\n\nNothing is changed now. The wizard opens with the current settings.", "Open the wizard"):
            self.win.go("create", spec=spec_from_container(c))

    def _rename(self, c):
        new = ask_text(self, f"Rename {c['name']}", "New container name", c["name"], "Rename", container_name)
        if new and new != c["name"]:
            used = [n for n, p in self.ctx.config.get_all_profiles().items() if p.get("container") == c["name"]]

            def done(_):
                for n in used:
                    p = self.ctx.config.get_profile(n)
                    p["container"] = new
                self.ctx.config.save()
                toast(self, f"Renamed to {new}." + (f" Updated profile {', '.join(used)}." if used else ""), "success")
                self.refresh()
            self.run(lambda: self.ctx.docker.rename_container(c["name"], new), done)

    def _remove(self, c):
        if c["status"] == "running":
            return show_error(self, "Stop the container before removing it.", "Container is running")
        if c["storage"] == "container":
            ok = confirm_typed(self, "This deletes the database", f"The database files of '{c['name']}' are inside the container. There is no volume or "
                               "folder that keeps them. Removing the container permanently deletes the database. Only dump files in the mapped folder remain.\n\n"
                               "Make sure you have a tested backup.", c["name"], "Delete container and database")
        else:
            kept = "\n".join(f"  {m['source']}" for m in c["mounts"])
            ok = confirm(self, f"Remove {c['name']}?", f"The container is removed. Its storage is kept:\n{kept or '  (none)'}", "Remove container", True)
        if ok:
            self.run(lambda: self.ctx.docker.remove_container(c["name"]),
                     lambda _: (toast(self, f"{c['name']} removed.", "success"), self.refresh()))


class LogWindow(QWidget):
    """Follows 'docker logs' until the window is closed."""
    def __init__(self, page, name):
        super().__init__()
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QVBoxLayout
        import collections
        import threading
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("page")
        self.setWindowTitle(f"Logs — {name}")
        self.resize(960, 600)
        v = QVBoxLayout(self)
        self.view, self.lines, self.stop = LogView(), collections.deque(), threading.Event()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find in the log, then press Enter")
        self.search.returnPressed.connect(lambda: self.view.find(self.search.text()) or (self.view.moveCursor(self.view.textCursor().MoveOperation.Start), self.view.find(self.search.text())))
        v.addLayout(row(self.search, button("Explain errors", lambda: page.win.go("diagnostics", text=self.view.toPlainText()))))
        v.addWidget(self.view)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._flush)
        self.timer.start(200)
        from app.logger import logger

        def follow():
            try:
                page.ctx.docker.stream(["logs", "-f", "--tail", "1000", container_name(name)], lambda l: self.lines.append(logger.scrub(l)), self.stop)
            except DockerError as e:
                self.lines.append(str(e))
        threading.Thread(target=follow, daemon=True).start()
        dress(self)
        page.win.children_windows.append(self)
        self.destroyed.connect(lambda _=None, s=self.stop: s.set())
        self.show()

    def _flush(self):
        batch = [self.lines.popleft() for _ in range(min(len(self.lines), 1000))]
        self.view.add(batch)


class ImagesPage(Page):
    title, subtitle = "Images", "An image that is already on this computer is never downloaded again"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("Pull Image", self.pull, icon_name="download")
        self.action("Import Image", self.import_, icon_name="import")
        self.action("Create Container", self.create, "primary", "add")
        self.table = DataTable([("Repository", "repository"), ("Tag", "tag"), ("Oracle", "oracle"), ("Size", "size_bytes", format_bytes), ("Created", "created"),
                                ("Used by", "used_by"), ("Image ID", "id")], empty="No images. Import a TAR file or pull an image.")
        self.table.menu_builder = self._menu
        self.table.activated.connect(lambda _: self.create())
        self.version = combo([("All images", ""), ("Oracle only", "any"), "11g", "12c", "18c", "19c", "21c", "23ai"])
        self.version.currentIndexChanged.connect(lambda _: self._fill())
        self.table.bar.insertWidget(1, self.version)
        self.add(self.table, 2)
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(lambda _: self.refresh())
        self.add(self.panel, 1)
        self.rows = []

    def on_show(self, do="", **kw):
        self.refresh()
        if do:
            QTimer.singleShot(150, {"import": self.import_, "pull": self.pull}[do])

    def refresh(self):
        self.run(self.ctx.docker.images, self._fill)

    def _fill(self, rows=None):
        self.rows = self.rows if rows is None else rows
        v = self.version.currentData() or ""
        self.table.set_rows([r for r in self.rows if not v or (r["oracle"] if v == "any" else r["oracle"] == v)])

    def _menu(self, m, r):
        m.addAction("Create container…", self.create)
        m.addAction("Inspect", lambda: self.run(lambda: json.dumps(self.ctx.docker.inspect("image", r["ref"]), indent=2),
                                                lambda text: text_dialog(self, r["ref"], text)))
        m.addAction("Update from registry…", lambda: self._pull(r["ref"], True))
        m.addAction("Export to TAR…", lambda: self._export(r))
        m.addAction("Add another name or tag…", lambda: self._tag(r))
        m.addAction("Remove…", lambda: self._remove(r))

    def create(self):
        r = self.need(self.table, "an image")
        if r:
            self.win.go("create", image=r["ref"])

    def import_(self):
        p = QFileDialog.getOpenFileName(self, "Import a Docker image", "", "Docker image archive (*.tar *.tar.gz *.tgz);;All files (*)")[0]
        if p:
            self.panel.watch(self.ctx.jobs.submit(f"Import {Path(p).name}", "image import", lambda j: (
                j.status("Importing the image (Docker does not report progress)"),
                j.log("Loaded: " + ", ".join(self.ctx.docker.load_image(p, j.log, j.stop_event)))), heavy=True))

    def pull(self):
        ref = ask_text(self, "Pull an image", "Repository and tag, for example princetufu/oracle19c:tufu", "", "Continue", image_ref)
        if ref:
            self._pull(ref, False)

    def _pull(self, ref, update):
        if ":" not in ref.split("/")[-1]:
            ref += ":latest"
        if any(r["ref"] == ref for r in self.rows) and not update:
            return show_info(self, f"{ref} is already on this computer, so it was not downloaded.\n\nTo get a newer version, right-click it and choose 'Update from registry'.")
        if confirm(self, "Download image?", f"{ref}\n\nOracle images are often 3 to 10 GB.", "Download"):
            self.panel.watch(self.ctx.jobs.submit(f"Pull {ref}", "image pull", lambda j: (
                j.status(f"Downloading {ref}"), self.ctx.docker.pull(ref, j.log, j.stop_event)), heavy=True))

    def _export(self, r):
        p = QFileDialog.getSaveFileName(self, "Export image", r["ref"].replace("/", "_").replace(":", "_") + ".tar", "TAR (*.tar)")[0]
        if p:
            self.panel.watch(self.ctx.jobs.submit(f"Export {r['ref']}", "image export", lambda j: (
                j.status("Exporting the image (Docker does not report progress)"),
                self.ctx.docker.save_image(r["ref"], p, j.log, j.stop_event), j.log(f"Saved {p}")), heavy=True))

    def _tag(self, r):
        new = ask_text(self, "Add a name", f"New repository:tag for {r['ref']}. The old name stays.", r["ref"], "Add", image_ref)
        if new:
            self.run(lambda: self.ctx.docker.tag_image(r["ref"], new), lambda _: self.refresh())

    def _remove(self, r):
        if r["used_by"]:
            return show_error(self, f"This image is used by: {r['used_by']}.", "Image is in use")
        if confirm(self, "Remove image?", f"{r['ref']} ({r['size']}) is deleted from this computer. You need the TAR file or the registry to get it back.", "Remove image", True):
            self.run(lambda: self.ctx.docker.remove_image(r["ref"]), lambda _: (toast(self, "Image removed.", "success"), self.refresh()))


class _SimpleList(Page):
    what, columns = "", []

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action(f"New {self.what}", self._new, "primary", "add")
        self.table = DataTable(self.columns, empty=f"No {self.what}s.")
        self.table.menu_builder = lambda m, r: m.addAction("Remove…", self._remove)
        remove = button("Remove…", self._remove, "danger", "trash")
        self.table.tools(remove), self.table.needs(remove)
        self.add(self.table, 1)

    def on_show(self, **kw):
        self.refresh()

    def refresh(self):
        self.run(getattr(self.ctx.docker, self.what + "s"), self.table.set_rows)

    def _new(self):
        n = ask_text(self, f"New {self.what}", "Name", ok="Create", check=container_name)
        if n:
            self.run(lambda: getattr(self.ctx.docker, f"create_{self.what}")(n), lambda _: self.refresh())


class VolumesPage(_SimpleList):
    title, subtitle, what = "Volumes", "Docker volumes keep database files when a container is removed", "volume"
    columns = [("Name", "name"), ("Driver", "driver"), ("Used by", "used_by")]

    def _remove(self):
        r = self.need(self.table, "a volume")
        if not r:
            return
        if r["used_by"]:
            return show_error(self, f"Used by {r['used_by']}.", "Volume is in use")
        if confirm_typed(self, "Delete volume and its data", "Everything in this volume, including any Oracle database files, is permanently deleted. "
                         "It cannot be undone.", r["name"], "Delete volume"):
            self.run(lambda: self.ctx.docker.remove_volume(r["name"]), lambda _: self.refresh())


class NetworksPage(_SimpleList):
    title, subtitle, what = "Networks", "Containers on the same network can reach each other by name", "network"
    columns = [("Name", "name"), ("Driver", "driver"), ("Scope", "scope"), ("ID", "id")]

    def _remove(self):
        r = self.need(self.table, "a network")
        if r and r["name"] in ("bridge", "host", "none"):
            return show_error(self, "This network belongs to Docker.")
        if r and confirm(self, "Remove network?", r["name"], "Remove", True):
            self.run(lambda: self.ctx.docker.remove_network(r["name"]), lambda _: self.refresh())


class EnginePage(Page):
    title, subtitle = "Docker Status", "Is Docker ready for Oracle?"

    def build(self):
        self.action("Refresh", self.refresh, icon_name="refresh")
        self.action("Open Docker Desktop", self._start, "primary", "play")
        c = Card()
        self.state = c.add(label("Checking…", "title"))
        self.facts = {k: label("", "", True) for k in ("Version", "Processors for Docker", "Memory for Docker", "Problem")}
        self.form = c.add(form(*self.facts.items()))
        self.add(c)
        self.more = Section("Technical details", "Paths, disk use and WSL")
        self.view = LogView()
        self.view.setMinimumHeight(260)
        self.more.add(self.view)
        self.add(self.more)
        self.help = h = Section("If Docker does not answer", "What to try")
        h.add(label("1. Open Docker Desktop and wait for 'Engine running'. The first start can take a few minutes.\n"
                    "2. If it stays on 'Starting', quit Docker Desktop from the tray icon and open it again.\n"
                    + ("3. Check WSL2: run  wsl --status  in PowerShell. Docker Desktop needs WSL2 or Hyper-V.\n" if system.current.guide_os == "windows" else
                     "3. Check that you installed Docker Desktop for the processor of this Mac: Apple silicon or Intel chip.\n")
                    + "4. Use Linux containers. Oracle images do not run as Windows containers.\n"
                    "5. Memory and CPU limits are in Docker Desktop > Settings > Resources, or in the .wslconfig file for WSL2 on Windows.\n\n"
                    "This application never changes Docker Desktop or WSL2 settings.", "", True))
        self.add(h)
        self.body.addStretch(1)

    def on_show(self, **kw):
        self.refresh()

    def _show(self, r):
        i, text = r
        up = i["running"]
        self.state.setText("Docker is running" if up else "Docker is not running")
        tint(self.state, "ok" if up else "error")
        values = {"Version": i["version"], "Processors for Docker": str(i["cpus"]), "Memory for Docker": format_bytes(i["memory"])} if up else {"Problem": i["error"]}
        for k, w in self.facts.items():
            w.setText(values.get(k, ""))
            self.form.setRowVisible(w, k in values)
        if not up:
            self.help.head.setChecked(True)
        self.view.setPlainText(text)
        self.win.set_docker_status(i)

    def refresh(self):
        def work():
            i = self.ctx.docker.engine_info()
            lines = [("Docker engine", "Running" if i["running"] else f"NOT RUNNING - {i['error']}"), ("Docker command", i["cli"] or "not found"),
                     ("Docker Desktop", i["desktop"] or "not found")]
            if i["running"]:
                lines += [("Version", i["version"]), ("Context", i["context"]), ("System", i["os"]), ("Containers", f"{i['os_type']} containers"),
                          ("WSL2 kernel", "Yes" if i["wsl2"] else f"No ({i['kernel']})"), ("CPUs", i["cpus"]), ("Memory", format_bytes(i["memory"])),
                          ("Disk use", "\n" + self.ctx.docker.call(["system", "df"], 60))]
            lines.append(("Processor", f"Docker {ARCH_NAMES.get(i.get('arch'), i.get('arch') or '?')}, this computer {ARCH_NAMES.get(system.current.machine(), system.current.machine())}"))
            if self.ctx.docker.wsl_status():
                lines.append(("WSL distributions", "\n" + self.ctx.docker.wsl_status()))
            return i, "\n".join(f"{k + ':':<20}{v}" for k, v in lines)
        self.run(work, self._show)

    def _start(self):
        self.guard(self.ctx.docker.start_desktop)
        toast(self, "Docker Desktop is opening. Press Refresh in a minute.")


class DockerMonitorPage(Page):
    title, subtitle = "Container Resources", "Measured by 'docker stats' while this page is open"

    def build(self):
        self.pause = self.action("Pause", self._pause, icon_name="stop")
        self.table = DataTable([("Container", "name"), ("CPU", "cpu", lambda v: f"{v:.1f}%"), ("Memory", "mem", format_bytes), ("Limit", "mem_limit", format_bytes),
                                ("Network in / out", "net"), ("Disk read / write", "block"), ("Processes", "pids"), ("Health", "health"), ("Started", "started")],
                               status_keys=["health"], empty="No running containers.")
        self.table.selected.connect(self._pick)
        g = QGridLayout()
        self.cpu, self.mem = LineChart("CPU", top=None), LineChart("Memory", top=100)
        for i, ch in enumerate((self.cpu, self.mem)):
            c = Card()
            c.add(ch)
            g.addWidget(c, 0, i)
        self.who = label("", "heading")
        self.add(self.who)
        self.add(g)
        self.add(self.table, 1)
        self.name, self.paused, self.busy = "", False, False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(max(3, self.ctx.settings.perf["refresh"] // 2) * 1000)

    def on_show(self, **kw):
        self._tick()

    def _pause(self):
        self.paused = not self.paused
        self.pause.setText("Resume" if self.paused else "Pause")

    def _pick(self):
        r = self.table.current()
        if r and r["name"] != self.name:
            self.name = r["name"]
            self.cpu.values, self.mem.values = [], []
            self.who.setText(self.name)

    def _tick(self):
        if self.paused or self.busy or not self.isVisible() or self.window().isMinimized():
            return
        self.busy = True

        def work():
            st = self.ctx.docker.stats()
            info = {c["name"]: c for c in self.ctx.docker.containers()} if st else {}
            return [{"name": n, **v, "health": info.get(n, {}).get("health", ""), "started": local_time(info.get(n, {}).get("started", ""))} for n, v in st.items()]

        def show(rows):
            self.busy = False
            self.table.set_rows(rows)
            if not self.name and rows:
                self.table.table.selectRow(0)
            r = next((x for x in rows if x["name"] == self.name), None)
            if r:
                self.cpu.push(r["cpu"])
                self.mem.push(100 * r["mem"] / r["mem_limit"] if r["mem_limit"] else 0)

        def fail(e):
            self.busy = False
            self.who.setText(str(e)[:200])
        self.run(work, show, fail)
