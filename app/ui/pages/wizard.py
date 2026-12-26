"""Create Oracle Container wizard: nine steps, no Docker commands to type."""

import json
import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLineEdit, QListWidget, QPlainTextEdit,
                               QRadioButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from app.security.validate import generate_password, image_ref
from app.services import container_spec as cs
from app.services.container_spec import GB, PROFILES, ContainerSpec
from app.services.docker_service import host_resources
from app.services.provision import STEPS, provision
from app.ui.theme import C, icon, status_color
from app.ui.widgets import (Card, DataTable, JobPanel, LogView, Page, PasswordEdit, PathEdit, button, combo, confirm, form, label, row, scroll,
                            show_error, toast)
from app.utils import format_bytes

TITLES = ["Image", "Database", "Ports", "Storage", "Resources", "Advanced", "Checks", "Review", "Create"]
CHARSETS = ["AL32UTF8", "WE8MSWIN1252", "WE8ISO8859P1", "WE8ISO8859P15", "UTF8", "TH8TISASCII", "ZHS16GBK", "JA16SJISTILDE"]


def parse_pairs(text: str, sep: str) -> list:
    out = []
    for line in text.splitlines():
        if line.strip():
            if sep not in line:
                raise ValueError(f"'{line.strip()}' must look like name{sep}value.")
            a, b = line.split(sep, 1)
            out.append((a.strip(), b.strip()))
    return out


class WizardPage(Page):
    title, subtitle = "Create Container", "A new Oracle database in 9 short steps"

    def build(self):
        self.action("Load template…", self._load)
        self.action("Save template…", self._save)
        self.facts, self.info, self.containers, self.images, self.checked = None, {}, [], [], False
        h = QHBoxLayout()
        self.steps = QListWidget()
        self.steps.setFixedWidth(165)
        for i, s in enumerate(TITLES):
            self.steps.addItem(f"{i + 1}.  {s}")
            self.steps.item(i).setFlags(Qt.ItemIsEnabled)
            self.steps.item(i).setSizeHint(QSize(100, 38))
        self.steps.itemClicked.connect(self._jump)
        h.addWidget(self.steps)
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.add(h, 1)
        for fn in (self._image, self._database, self._ports, self._storage, self._resources, self._advanced, self._checks, self._review, self._create):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(12, 0, 0, 0)
            fn(v)
            self.stack.addWidget(w)
        self.message = label("", "error", True)
        self.add(self.message)
        self.back, self.next = button("Back", lambda: self._go(self.stack.currentIndex() - 1)), button("Next", self._next, "primary")
        self.add(row(None, self.back, self.next, stretch=False))
        self._show(0)

    # ---- steps
    def _image(self, v):
        c = Card("Choose an image that is already on this computer")
        self.image_table = DataTable([("Repository", "repository"), ("Tag", "tag"), ("Oracle", "oracle"), ("Size", "size"), ("Used by", "used_by")],
                                     search=False, empty="No Oracle image was found. Import a TAR file or pull an image.")
        self.image_table.selected.connect(self._picked)
        c.add(self.image_table)
        self.all_images = QCheckBox("Show images that do not look like Oracle")
        self.all_images.toggled.connect(lambda _: self._fill_images())
        c.add(row(self.all_images, None, button("Import from TAR…", lambda: self.win.go("images", do="import")),
                  button("Pull from registry…", lambda: self.win.go("images", do="pull")), stretch=False))
        v.addWidget(c, 1)
        d = Card()
        self.image = QLineEdit()
        self.image.setPlaceholderText("repository:tag")
        self.image.editingFinished.connect(self._probe)
        self.kind = combo([(p.title, k) for k, p in PROFILES.items()])
        self.kind.currentIndexChanged.connect(lambda _: self._profile_changed())
        self.version = combo(["12c", "19c", "11g", "18c", "21c", "23ai"])
        d.add(form(("Image", self.image), ("Image type", self.kind), ("Oracle version", self.version)))
        self.fact_text = d.add(label("", "muted", True))
        v.addWidget(d)

    def _database(self, v):
        c = Card("Container and database")
        self.name, self.sid, self.pdb = QLineEdit("oracle12c-new"), QLineEdit("ORCLCDB"), QLineEdit("ORCLPDB1")
        self.password, self.password2 = PasswordEdit(), PasswordEdit()
        self.charset, self.edition, self.tz = combo(CHARSETS), combo([("Image default", ""), "ENTERPRISE", "STANDARD"]), QLineEdit("Asia/Phnom_Penh")
        self.charset.setEditable(True)
        self.service = label("", "muted")
        show = lambda *_: self.service.setText(f"{self.pdb.text() or self.sid.text()}   (used to connect)")
        self.pdb.textChanged.connect(show), self.sid.textChanged.connect(show)
        show()
        c.add(form(("Container name", self.name), ("Oracle SID", self.sid), ("Pluggable database (PDB)", self.pdb), ("Service name", self.service),
                   ("SYS and SYSTEM password", self.password), ("Repeat password", self.password2)))
        c.add(row(button("Generate a strong password", self._generate), button("Copy password", lambda: QApplication.clipboard().setText(self.password.text()))))
        c.add(form(("Character set", self.charset), ("Edition", self.edition), ("Time zone", self.tz)))
        self.db_note = c.add(label("", "muted", True))
        c.add(label("AL32UTF8 is recommended: it stores Khmer correctly. The character set cannot be changed later.", "muted", True))
        self.in_env = QCheckBox("Pass the password as an environment variable (visible in 'docker inspect')")
        c.add(self.in_env)
        v.addWidget(c)
        v.addStretch(1)

    def _ports(self, v):
        c = Card("Ports on this computer")
        self.port, self.em = QSpinBox(), QSpinBox()
        self.port.setRange(1, 65535), self.em.setRange(0, 65535)
        self.em.setSpecialValueText("Not published")
        self.cport = QSpinBox()
        self.cport.setRange(1, 65535), self.cport.setValue(1521)
        self.port_note = label("", "muted", True)
        self.port.valueChanged.connect(lambda _: self._port_state())
        c.add(form(("Database port on Windows", self.port), ("Listener port in the container", self.cport), ("Enterprise Manager Express port", self.em)))
        c.add(row(button("Suggest free ports", self._suggest), self.port_note))
        self.extra_ports = QPlainTextEdit()
        self.extra_ports.setMaximumHeight(70)
        self.extra_ports.setPlaceholderText("One per line, Windows port:container port, for example 8080:8080")
        c.add(form(("More ports", self.extra_ports)))
        v.addWidget(c)
        n = Card("Who can connect")
        self.local, self.lan = QRadioButton("Only this computer (recommended)"), QRadioButton("Other computers on the network too")
        self.local.setChecked(True)
        warn = label("The database port will be open to your whole network. Use a strong password. In Windows Security > Firewall > Advanced settings, "
                     "create an inbound rule for this port that allows only the addresses you trust. This application does not change the firewall.", "warning", True)
        warn.hide()
        self.lan.toggled.connect(warn.setVisible)
        n.add(self.local), n.add(self.lan), n.add(warn)
        v.addWidget(n)
        v.addStretch(1)

    def _storage(self, v):
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 8, 0)
        m = Card("Database")
        self.new_db, self.reuse = QRadioButton("Create a new database (the storage must be empty)"), QRadioButton("Reuse an existing database storage location")
        self.new_db.setChecked(True)
        m.add(self.new_db), m.add(self.reuse)
        m.add(label("When you reuse a database, enter its own SID, PDB and SYSTEM password in step 2. Nothing in the storage is overwritten.", "muted", True))
        iv.addWidget(m)
        c = Card("Database files")
        self.use_volume, self.use_folder = QRadioButton("Docker volume (recommended: fast and reliable)"), QRadioButton("Windows folder")
        self.use_volume.setChecked(True)
        self.volume, self.data_folder, self.data_path = QLineEdit(), PathEdit(placeholder="C:\\Oracle12cData\\oradata"), QLineEdit("/opt/oracle/oradata")
        self.data_folder.setEnabled(False)
        self.use_folder.toggled.connect(lambda on: (self.data_folder.setEnabled(on), self.volume.setEnabled(not on), bad.setVisible(on)))
        c.add(self.use_volume), c.add(form(("Volume name", self.volume)))
        c.add(self.use_folder), c.add(form(("Windows folder", self.data_folder)))
        bad = label("Oracle often fails to initialize, or runs slowly, when its database files are on a Windows folder. Prefer a Docker volume here "
                    "and keep Windows folders for dump files.", "warning", True)
        bad.hide()
        c.add(bad), c.add(form(("Path in the container", self.data_path)))
        iv.addWidget(c)
        d = Card("Dump files (backup and restore)")
        self.dump_folder, self.dump_path = PathEdit(placeholder="C:\\Oracle12cData\\dpdump"), QLineEdit("/opt/oracle/dpdump")
        self.disk = label("", "muted")
        self.dump_folder.changed.connect(self._disk)
        d.add(form(("Windows folder", self.dump_folder), ("Path in the container", self.dump_path))), d.add(self.disk)
        d.add(label("The folder is created if it does not exist. Several databases should not share one dump folder.", "muted", True))
        self.mounts = QPlainTextEdit()
        self.mounts.setMaximumHeight(70)
        self.mounts.setPlaceholderText("One per line: C:\\Scripts => /opt/oracle/scripts/startup    (add  ,ro  for read-only)")
        d.add(form(("More mappings", self.mounts)))
        iv.addWidget(d)
        iv.addStretch(1)
        v.addWidget(scroll(inner))

    def _resources(self, v):
        c = Card("Limits")
        self.mem, self.cpus, self.shm = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
        self.mem.setRange(0, 512), self.mem.setSuffix(" GB"), self.mem.setSingleStep(0.5), self.mem.setSpecialValueText("No limit")
        self.cpus.setRange(0, 128), self.cpus.setSpecialValueText("No limit"), self.cpus.setSingleStep(1)
        self.shm.setRange(0.1, 64), self.shm.setSuffix(" GB"), self.shm.setValue(1), self.shm.setSingleStep(0.5)
        self.restart = combo([("Unless stopped", "unless-stopped"), ("No", "no"), ("Always", "always"), ("On failure", "on-failure")])
        c.add(form(("Memory", self.mem), ("CPUs", self.cpus), ("Shared memory", self.shm), ("Restart policy", self.restart)))
        c.add(row(button("Use recommended values", self._recommend)))
        self.res = c.add(label("", "muted", True))
        v.addWidget(c)
        v.addStretch(1)

    def _advanced(self, v):
        c = Card("Advanced (optional)")
        self.env, self.labels, self.args = QPlainTextEdit(), QPlainTextEdit(), QLineEdit()
        for w, p in ((self.env, "NAME=value, one per line"), (self.labels, "name=value, one per line")):
            w.setMaximumHeight(90), w.setPlaceholderText(p)
        self.network, self.health = combo([("Default (bridge)", "")]), QSpinBox()
        self.health.setRange(0, 3600), self.health.setSuffix(" s"), self.health.setSpecialValueText("Image default")
        self.args.setPlaceholderText("Arguments passed to the image, separated by spaces")
        self.env_note = label("", "muted", True)
        c.add(form(("Environment variables", self.env), ("", self.env_note), ("Labels", self.labels), ("Network", self.network),
                   ("Health check every", self.health), ("Startup arguments", self.args)))
        v.addWidget(c)
        v.addStretch(1)

    def _checks(self, v):
        c = Card("Checks before creation")
        self.check_table = DataTable([("Check", "title"), ("Result", "status"), ("Details", "detail")], search=False, status_keys=["status"], empty="Checking…")
        c.add(self.check_table)
        c.add(row(button("Check again", self._run_checks, icon_name="refresh")))
        v.addWidget(c, 1)

    def _review(self, v):
        c = Card("Command that will run")
        c.add(label("Passwords are never part of the command.", "muted"))
        self.preview = LogView()
        c.add(self.preview)
        c.add(row(button("Copy command", lambda: (QApplication.clipboard().setText(self.preview.toPlainText()), toast(self, "Copied."))),
                  button("Export PowerShell script…", lambda: self._export("ps1")), button("Export Docker Compose…", lambda: self._export("yml")),
                  button("Save template…", self._save)))
        v.addWidget(c, 1)

    def _create(self, v):
        c = Card("Creating the database")
        self.progress = c.add(label("", "muted", True))
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(self._finished)
        c.add(self.panel)
        c.box.setStretchFactor(self.panel, 1)
        c.add(label("A new database takes 10 to 30 minutes. You can use the rest of the application while it runs.", "muted", True))
        self.after = row(button("Create a backup", lambda: self.win.go("backup")), button("Open SQL Workspace", lambda: self.win.go("sql")),
                         button("Create another container", self._reset))
        self.after_box = QWidget()
        self.after_box.setLayout(self.after)
        self.after_box.hide()
        c.add(self.after_box)
        v.addWidget(c, 1)

    # ---- opening and loading
    def on_show(self, image="", spec=None, **kw):
        def work():
            d = self.ctx.docker
            info = d.engine_info()
            return (info, d.images(), d.containers(), d.networks()) if info["running"] else (info, [], [], [])

        def show(r):
            self.info, self.images, self.containers, nets = r
            if not self.info["running"]:
                self.message.setText(self.info["error"])
            self.network.clear()
            self.network.addItem("Default (bridge)", "")
            for n in nets:
                if n["name"] not in ("bridge", "host", "none"):
                    self.network.addItem(n["name"], n["name"])
            self._fill_images()
            if not self.port.property("chosen"):
                self._suggest()
                self._recommend()
                self.port.setProperty("chosen", True)
            if spec:
                self._apply(spec)
                self._suggest()
            if image:
                self.image.setText(image)
            if spec or image:
                self._probe()
        if self.panel.job and self.panel.job.active:
            return
        if image or spec:
            self._reset()
        self.run(work, show)

    def _fill_images(self):
        rows = [r for r in self.images if r["oracle"] or self.all_images.isChecked()]
        self.image_table.set_rows(rows)
        if not self.image.text() and rows:
            self.image_table.table.selectRow(0)

    def _picked(self):
        r = self.image_table.current()
        if r and r["ref"] != self.image.text():
            self.image.setText(r["ref"])
            self._probe()

    def _probe(self):
        ref = self.image.text().strip()
        if not ref or (self.facts and self.facts.ref == ref):
            return
        self.facts = None
        self.fact_text.setText("Reading the image…")

        def show(f):
            if self.image.text().strip() != f.ref:
                return
            self.facts = f
            self.kind.setCurrentIndex(self.kind.findData(f.profile))
            if f.version:
                self.version.setCurrentText(f.version)
            self.fact_text.setText(f"{'Verified' if f.verified else 'Not verified'}: {f.detail} "
                                   + (f"Oracle {f.full_version}. " if f.full_version else "Check the Oracle version yourself. ")
                                   + (f"Supported settings: {', '.join(x for x in f.variables if x.startswith(('ORACLE_', 'DB_')) and x not in ('ORACLE_BASE', 'ORACLE_HOME'))}." if f.verified else ""))
            self._profile_changed()

        def fail(e):
            self.fact_text.setText("This image is not on this computer. Import or pull it first." if "No such image" in str(e) or "not found" in str(e).lower() else str(e))
        self.run(lambda: cs.probe_image(self.ctx.docker, image_ref(ref)), show, fail)

    def _profile_changed(self):
        p, f = PROFILES[self.kind.currentData()], self.facts
        can = lambda var: bool(var) and not (f and f.verified and var not in f.variables)
        for w, var in ((self.sid, p.sid), (self.pdb, p.pdb), (self.charset, p.charset), (self.edition, p.edition)):
            w.setEnabled(can(var))
            w.setToolTip("" if can(var) else "This image does not support this setting.")
        if not can(p.sid):
            self.sid.setText(p.default_sid)
        if not can(p.edition):
            self.edition.setCurrentIndex(0)
        self.em.setEnabled(bool(p.em_port))
        self.data_path.setText(p.data_path)
        self.in_env.setVisible(p.generates_password)
        self.db_note.setText(p.note or ("The password is set inside the database after it starts, so it is not stored in the container's settings."
                                        if p.generates_password else f"This image needs the password in {p.password}. Anyone who can run 'docker inspect' can read it."))
        tag = self.version.currentText()
        auto = re.fullmatch(r"oracle\w+-new\d*", self.name.text())
        if auto:
            taken, n, name = {c["name"] for c in self.containers}, 1, f"oracle{tag}-new"
            while name in taken:
                n, name = n + 1, f"oracle{tag}-new{n + 1}"
            self.name.setText(name)
        if not self.volume.text() or self.volume.text().endswith("-data"):
            self.volume.setText(self.name.text() + "-data")
        if not self.dump_folder.text():
            self.dump_folder.setText(f"C:\\OracleData\\{self.name.text()}\\dpdump")
        self.env_note.setText(f"Read by this image: {', '.join(f.variables)}" if f and f.verified else "The variables of this image are not known.")

    def _generate(self):
        p = generate_password()
        self.password.setText(p), self.password2.setText(p)
        toast(self, "Password created. It will be saved in Windows Credential Manager with the connection.")

    def _suggest(self):
        taken = cs.reserved_ports(self.containers)
        try:
            self.port.setValue(cs.suggest_port(1521, taken))
            if self.em.isEnabled() and self.em.value():
                self.em.setValue(cs.suggest_port(5500, taken))
        except ValueError as e:
            self.port_note.setText(str(e))
        self._port_state()

    def _port_state(self):
        p, taken = self.port.value(), cs.reserved_ports(self.containers)
        used = f"used by {taken[p]}" if p in taken else "used by another program" if cs.port_in_use(p) else ""
        self.port_note.setText(f"Port {p} is {used or 'free'}.")
        self.port_note.setStyleSheet(f"color: {C['error'] if used else C['ok']};")

    def _disk(self, text):
        import shutil
        try:
            self.disk.setText(f"{format_bytes(shutil.disk_usage(Path(text).anchor).free)} free on {Path(text).anchor}" if Path(text).is_absolute() else "")
        except OSError:
            self.disk.setText("This drive is not available.")

    def _recommend(self):
        h, p = host_resources(), PROFILES[self.kind.currentData()]
        r = cs.recommend_resources(self.info.get("memory", 0), self.info.get("cpus", 0), h["ram_total"], h["ram_free"], p.min_memory)
        self.mem.setValue(r["memory"] / GB), self.cpus.setValue(r["cpus"])
        self.res.setText(f"This computer: {format_bytes(h['ram_total'])} RAM ({format_bytes(h['ram_free'])} free), {h['cpus']} logical CPUs.\n"
                         f"Docker may use: {format_bytes(self.info.get('memory', 0))} RAM, {self.info.get('cpus', 0)} CPUs.\n"
                         f"Recommended: half of Docker's memory, at least {format_bytes(p.min_memory)}."
                         + ("\nLittle memory is free now. Close other programs before you create the database." if r["tight"] else ""))

    # ---- spec
    def spec(self) -> ContainerSpec:
        mounts = []
        for src, target in parse_pairs(self.mounts.toPlainText(), "=>"):
            ro = target.lower().endswith(",ro")
            mounts.append((src, target[:-3].strip() if ro else target, ro))
        try:
            ports = [(int(a), int(b)) for a, b in parse_pairs(self.extra_ports.toPlainText(), ":")]
        except ValueError:
            raise ValueError("More ports: use one 'Windows port:container port' per line.")
        env = dict(parse_pairs(self.env.toPlainText(), "="))
        for k in env:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
                raise ValueError(f"'{k}' is not a valid variable name.")
        p = PROFILES[self.kind.currentData()]
        return ContainerSpec(
            image=image_ref(self.image.text()), name=self.name.text().strip(), profile=p.key, version=self.version.currentText(),
            sid=self.sid.text().strip().upper(), pdb=self.pdb.text().strip().upper(), password=self.password.text(), password_in_env=self.in_env.isChecked(),
            charset=self.charset.currentText().strip().upper() if self.charset.isEnabled() else "", edition=self.edition.currentData() or "", timezone=self.tz.text().strip(),
            host_port=self.port.value(), container_port=self.cport.value(), em_host_port=self.em.value() if self.em.isEnabled() else 0, extra_ports=ports,
            lan_access=self.lan.isChecked(), storage="volume" if self.use_volume.isChecked() else "folder", volume=self.volume.text().strip(),
            data_folder=self.data_folder.text(), data_path=self.data_path.text().strip(), dump_folder=self.dump_folder.text(), dump_path=self.dump_path.text().strip(),
            extra_mounts=mounts, reuse_database=self.reuse.isChecked(), memory=int(self.mem.value() * GB), cpus=self.cpus.value(), shm=int(self.shm.value() * GB),
            restart=self.restart.currentData(), network=self.network.currentData() or "", env=env, labels=dict(parse_pairs(self.labels.toPlainText(), "=")),
            health_interval=self.health.value(), arguments=self.args.text().split())

    def _apply(self, s: ContainerSpec):
        self.image.setText(s.image), self.kind.setCurrentIndex(max(0, self.kind.findData(s.profile))), self.name.setText(s.name)
        if s.version:
            self.version.setCurrentText(s.version)
        self.sid.setText(s.sid), self.pdb.setText(s.pdb), self.charset.setCurrentText(s.charset), self.tz.setText(s.timezone)
        self.edition.setCurrentIndex(max(0, self.edition.findData(s.edition)))
        self.port.setValue(s.host_port), self.cport.setValue(s.container_port), self.em.setValue(s.em_host_port)
        self.extra_ports.setPlainText("\n".join(f"{a}:{b}" for a, b in s.extra_ports))
        (self.lan if s.lan_access else self.local).setChecked(True)
        (self.reuse if s.reuse_database else self.new_db).setChecked(True)
        (self.use_volume if s.storage == "volume" else self.use_folder).setChecked(True)
        self.volume.setText(s.volume or s.name + "-data"), self.data_folder.setText(s.data_folder), self.data_path.setText(s.data_path)
        self.dump_folder.setText(s.dump_folder), self.dump_path.setText(s.dump_path)
        self.mounts.setPlainText("\n".join(f"{a} => {b}{',ro' if ro else ''}" for a, b, ro in s.extra_mounts))
        if s.memory:
            self.mem.setValue(s.memory / GB)
        self.cpus.setValue(s.cpus), self.shm.setValue(s.shm / GB), self.restart.setCurrentIndex(max(0, self.restart.findData(s.restart)))
        self.env.setPlainText("\n".join(f"{k}={v}" for k, v in s.env.items())), self.labels.setPlainText("\n".join(f"{k}={v}" for k, v in s.labels.items()))
        self.health.setValue(s.health_interval), self.args.setText(" ".join(s.arguments))
        self.port.setProperty("chosen", True)

    def _save(self):
        def go():
            s = self.spec()
            p = QFileDialog.getSaveFileName(self, "Save template", f"{s.name}.json", "Template (*.json)")[0]
            if p:
                Path(p).write_text(json.dumps(s.template(), indent=2, ensure_ascii=False), encoding="utf-8")
                toast(self, "Template saved without passwords.", "success")
        self.guard(go)

    def _load(self):
        def go():
            p = QFileDialog.getOpenFileName(self, "Load template", "", "Template (*.json)")[0]
            if p:
                self._apply(ContainerSpec.from_template(json.loads(Path(p).read_text(encoding="utf-8"))))
                self._probe()
        self.guard(go)

    def _export(self, kind):
        def go():
            s = self.spec()
            p = QFileDialog.getSaveFileName(self, "Export", f"{s.name}.{kind}", "PowerShell (*.ps1)" if kind == "ps1" else "Docker Compose (*.yml)")[0]
            if p:   # PowerShell 5 needs the BOM to read Khmer folder names
                Path(p).write_text(cs.powershell_script(s) if kind == "ps1" else cs.compose_yaml(s), encoding="utf-8-sig" if kind == "ps1" else "utf-8")
                toast(self, f"Saved {p}", "success")
        self.guard(go)

    # ---- navigation
    def _show(self, i):
        self.stack.setCurrentIndex(i)
        self.message.setText("")
        for n in range(len(TITLES)):
            it = self.steps.item(n)
            it.setText(f"  {'✓' if n < i else n + 1}   {TITLES[n]}")
            it.setForeground(QColor(C["ok"] if n < i else C["text"] if n == i else C["muted"]))
            it.setBackground(QColor(C["sel"]) if n == i else QBrush())
            font = it.font()
            font.setBold(n == i)
            it.setFont(font)
        self.steps.setCurrentRow(i)
        self.back.setEnabled(0 < i < 8)
        self.next.setVisible(i < 8)
        self.next.setText("Create container" if i == 7 else "Next")
        self.next.setEnabled(True)

    def _jump(self, item):
        """Go back to a finished step. Going forward needs Next, which checks each step."""
        n = self.steps.row(item)
        if n < self.stack.currentIndex() < 8:
            self._show(n)

    def _go(self, i):
        if i >= 0:
            self._show(i)

    def _next(self):
        i = self.stack.currentIndex()
        try:
            s = self.spec()
            if i == 0 and not self.facts:
                raise ValueError("Choose an image and wait until it has been read.")
            if i == 1:
                if s.password != self.password2.text():
                    raise ValueError("The two passwords are not the same.")
                status, detail = cs.check_password(s)
                if status == cs.FAIL and self.new_db.isChecked():
                    raise ValueError(detail)
            if i == 7:
                return self._start(s)
        except ValueError as e:
            return self.message.setText(str(e))
        self._show(i + 1)
        if i + 1 == 6:
            self._run_checks()
        if i + 1 == 7:
            self.preview.setPlainText(cs.preview_command(s))

    def _run_checks(self):
        s = self.spec()
        self.next.setEnabled(False)
        self.check_table.set_rows([])

        def show(checks):
            self.check_table.set_rows([{"title": c.title, "status": c.status, "detail": c.detail} for c in checks])
            bad = sum(c.status == cs.FAIL for c in checks)
            if self.stack.currentIndex() == 6:
                self.next.setEnabled(not bad)
                self.message.setText(f"{bad} problem(s) must be fixed before the container can be created." if bad else "")
        self.run(lambda: cs.preflight(self.ctx.docker, s, self.facts), show)

    def _start(self, s: ContainerSpec):
        where = f"Docker volume {s.volume}" if s.storage == "volume" else s.data_folder
        if not confirm(self, "Create this container?", f"{s.name} from {s.image}\n{'Reuse the database in' if s.reuse_database else 'New database in'} {where}\n"
                       f"Port {s.host_port}, {format_bytes(s.memory) if s.memory else 'no memory limit'}", "Create container"):
            return
        self._show(8)
        self.after_box.hide()
        self.progress.setText("  →  ".join(STEPS))
        facts = self.facts
        name = f"Oracle {s.version} - {s.name}"
        self.panel.watch(self.ctx.jobs.submit(f"Create {s.name}", "container creation", lambda j: provision(
            j, self.ctx.docker, s, facts, lambda prof: self.ctx.register_profile(name, prof))))

    def _finished(self, job):
        self.after_box.show()
        if job.state in ("Completed", "Completed with warnings") and job.result:
            self.ctx.profiles.switch_profile(job.result["profile_name"])
            self.win.reload_profiles()
            toast(self, f"The database is ready. Connection '{job.result['profile_name']}' was saved and is active.", "success")

    def _reset(self):
        self.password.clear(), self.password2.clear()
        self._show(0)
