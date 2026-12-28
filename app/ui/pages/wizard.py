"""Create an Oracle container: Quick Create on one page, or nine steps with every option. Both edit the same configuration."""

import json
import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit,
                               QRadioButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from app import system
from app.security.validate import generate_password, image_ref
from app.services import container_spec as cs
from app.services.container_spec import GB, PROFILES, ContainerSpec
from app.services.docker_service import host_resources
from app.services import provision as pv
from app.ui.i18n import t
from app.ui.theme import C, bind, tint
from app.ui.widgets import (Card, DataTable, JobPanel, LogView, Page, PasswordEdit, PathEdit, button, combo, confirm, flow, form, label, row, scroll,
                            show_error, toast)
from app.utils import format_bytes

# Shown first when they are on this computer. Any other Oracle image works too, and nothing is downloaded by itself.
PREFERRED = ("hunsreng/oracle12c:tufu", "princetufu/oracle19c:tufu")
TITLES = ["Image", "Database", "Ports", "Storage", "Resources", "Advanced", "Checks", "Review", "Create"]
CHARSETS = ["AL32UTF8", "WE8MSWIN1252", "WE8ISO8859P1", "WE8ISO8859P15", "UTF8", "TH8TISASCII", "ZHS16GBK", "JA16SJISTILDE"]


class Message(QLabel):
    """Takes no space while there is nothing to say."""
    def __init__(self, text, role):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText), self.setWordWrap(True), self.setProperty("role", role)
        self.hide()

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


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
    title, subtitle = "Create Container", "A new Oracle database in Docker"

    def build(self):
        self.switch = self.action("Advanced options", self._toggle_mode, icon_name="settings")
        self.action("Load template…", self._load)
        self.action("Save template…", self._save)
        self.facts, self.info, self.containers, self.images, self.checked = None, {}, [], [], False
        self.made, self.quick_review = None, False        # the configuration of the container that was created last
        self.advanced = QWidget()
        h = QHBoxLayout(self.advanced)
        h.setContentsMargins(0, 0, 0, 0)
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
        self.quick = QWidget()
        self.add(self.quick, 1)
        self.add(self.advanced, 1)
        for fn in (self._image, self._database, self._ports, self._storage, self._resources, self._advanced, self._checks, self._review, self._create):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(12, 0, 0, 0)
            fn(v)
            self.stack.addWidget(w)
        self._quick()
        self.message = Message("", "error")
        self.add(self.message)
        self.back, self.next = button("Back", self._back), button("Next", self._next, "primary")
        self.add(row(None, self.back, self.next, stretch=False))
        self._show(0)
        self._mode(True)
        bind(self, lambda: self._mark(self.stack.currentIndex()))

    # ---- quick create
    def _quick(self):
        v = QVBoxLayout(self.quick)
        v.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(14)
        c = Card("Image and name")
        self.q_image, self.q_name = combo([]), QLineEdit()
        self.q_image.setMinimumWidth(300)
        self.q_facts = label("", "muted", True)
        c.add(form(("Oracle image on this computer", self.q_image), ("", self.q_facts), ("Container name", self.q_name)))
        self.q_none = QWidget()
        n = QVBoxLayout(self.q_none)
        n.setContentsMargins(0, 0, 0, 0)
        n.addWidget(label("No Oracle image was found on this computer. Import a TAR file, or pull an image from a registry you trust.", "warning", True))
        n.addWidget(flow(button("Import from TAR…", lambda: self.win.go("images", do="import"), icon_name="import"), button("Pull from registry…", lambda: self.win.go("images", do="pull"), icon_name="download")))
        c.add(self.q_none)
        box.addWidget(c)
        p = Card("Password of SYS and SYSTEM")
        self.q_pass, self.q_pass2 = PasswordEdit(), PasswordEdit()
        p.add(form(("Password", self.q_pass), ("Repeat password", self.q_pass2)))
        p.add(flow(button("Generate a strong password", self._generate), button("Copy password", lambda: QApplication.clipboard().setText(self.password.text()))))
        box.addWidget(p)
        s = Card("Port and storage")
        self.q_port, self.q_volume, self.q_dump = QSpinBox(), QLineEdit(), PathEdit(placeholder=system.current.dump_folder("oracle12c"))
        self.q_port.setRange(1, 65535)
        self.q_note = label("", "muted")
        s.add(form(("Database port on Windows", self.q_port), ("", self.q_note), ("Docker volume for the database", self.q_volume), ("Windows folder for dump files", self.q_dump)))
        s.add(label("The database is kept in a Docker volume, which is fast and survives removing the container. Dump files for backup and restore go to the Windows folder. "
                    "To keep the database itself in a Windows folder, or to reuse an existing one, open Advanced options.", "muted", True))
        box.addWidget(s)
        r = Card("Memory and processors")
        self.q_res = r.add(label("", "", True))
        r.add(flow(button("Use recommended values", self._recommend)))
        box.addWidget(r)
        box.addStretch(1)
        v.addWidget(scroll(inner))
        # Two views of one configuration: whatever is typed here is in the advanced steps too, and the other way round
        for a, b in ((self.q_name, self.name), (self.q_pass, self.password), (self.q_pass2, self.password2), (self.q_volume, self.volume), (self.q_dump.edit, self.dump_folder.edit)):
            a.textChanged.connect(b.setText), b.textChanged.connect(a.setText)
            a.setText(b.text())
        self.q_port.valueChanged.connect(self.port.setValue), self.port.valueChanged.connect(self.q_port.setValue)
        self.q_image.activated.connect(lambda _: (self.image.setText(self.q_image.currentData() or ""), self._probe()))
        self.image.textChanged.connect(self._sync_image)
        for w in (self.mem, self.cpus):
            w.valueChanged.connect(lambda _: self._sync_quick())
        for w in (self.use_folder, self.reuse):
            w.toggled.connect(lambda _: self._sync_quick())
        self._sync_quick()

    def _sync_image(self, ref):
        i = self.q_image.findData(ref)
        if i < 0 and ref:
            self.q_image.addItem(ref, ref)
            i = self.q_image.count() - 1
        self.q_image.setCurrentIndex(i)

    def _sync_quick(self):
        mem = f"{self.mem.value():g} GB" if self.mem.value() else "no limit"
        self.q_res.setText(f"{t('Memory')}: {mem}     {t('CPUs')}: {f'{self.cpus.value():g}' if self.cpus.value() else 'no limit'}")
        self.q_volume.setEnabled(self.use_volume.isChecked())
        self.q_volume.setToolTip("" if self.use_volume.isChecked() else t("The advanced options keep the database in a Windows folder"))

    def _mode(self, quick):
        self.is_quick = quick
        self.quick.setVisible(quick), self.advanced.setVisible(not quick)
        self.switch.setText(t("Advanced options" if quick else "Quick Create"))
        self.message.setText("")
        i = self.stack.currentIndex()
        self.back.setVisible(not quick)
        self.next.setVisible(quick or i < 8)
        self.next.setEnabled(True)
        self.next.setText(t("Review and create" if quick else "Create container" if i == 7 else "Next"))

    def _toggle_mode(self):
        if self.panel.job and self.panel.job.active:
            return toast(self, "A container is being created. Wait until it is finished.", "warning")
        self.quick_review = False
        if self.is_quick:
            self._show(0)
            self._mode(False)
        else:
            self._mode(True)

    def _back(self):
        if self.quick_review:       # came from Quick Create: return there, with everything still filled in
            self.quick_review = False
            return self._mode(True)
        self._go(self.stack.currentIndex() - 1)

    def _review_quick(self):
        try:
            s = self.spec()
            if not self.facts:
                raise ValueError("Choose an image and wait until it has been read.")
            if s.password != self.password2.text():
                raise ValueError("The two passwords are not the same.")
            status, detail = cs.check_password(s)
            if status == cs.FAIL:
                raise ValueError(detail)
        except ValueError as e:
            return self.message.setText(str(e))
        self.quick_review = True
        self._show(6)
        self._mode(False)
        self._run_checks()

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
        self.emulate = QCheckBox("Run with emulation (slow, not reliable for Oracle)")
        self.emulate_note = label("", "warning", True)
        self.emulate.hide(), self.emulate_note.hide()       # only for an image that is made for another processor
        d.add(self.emulate), d.add(self.emulate_note)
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
        self.volume, self.data_folder, self.data_path = QLineEdit(), PathEdit(placeholder=system.current.example("OracleData", "oracle12c", "oradata")), QLineEdit("/opt/oracle/oradata")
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
        self.dump_folder, self.dump_path = PathEdit(placeholder=system.current.dump_folder("oracle12c")), QLineEdit("/opt/oracle/dpdump")
        self.disk = label("", "muted")
        self.dump_folder.changed.connect(self._disk)
        d.add(form(("Windows folder", self.dump_folder), ("Path in the container", self.dump_path))), d.add(self.disk)
        d.add(label("The folder is created if it does not exist. Several databases should not share one dump folder.", "muted", True))
        self.mounts = QPlainTextEdit()
        self.mounts.setMaximumHeight(70)
        self.mounts.setPlaceholderText(f"One per line: {system.current.example('Scripts')} => /opt/oracle/scripts/startup    (add  ,ro  for read-only)")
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
                  button("Export PowerShell script…" if system.current.shell == "powershell" else "Export shell script…", lambda: self._export("sh" if system.current.shell == "bash" else "ps1")), button("Export Docker Compose…", lambda: self._export("yml")),
                  button("Save template…", self._save)))
        v.addWidget(c, 1)

    def _create(self, v):
        c = Card("Creating the database")
        self.progress = c.add(label("", "", True))
        self.verdict = c.add(label("", "heading", True))
        self.panel = JobPanel(self.ctx)
        self.panel.finished.connect(self._finished)
        c.add(self.panel)
        c.box.setStretchFactor(self.panel, 1)
        c.add(label("A new database takes 10 to 30 minutes. You can use the rest of the application while it runs.", "muted", True))
        self.b_wait = button("Continue waiting and test again", self._again, "primary", "refresh", "Checks the same container again. Nothing is created or removed.")
        self.b_edit = button("Edit connection", self._edit_connection, icon_name="plug")
        self.b_logs = button("Container logs", self._logs, icon_name="log")
        self.b_help = button("Error Diagnostics", lambda: self.win.go("diagnostics", text="\n".join(self.panel.job.lines) if self.panel.job else ""), icon_name="alert")
        self.b_good = [button("Create a backup", lambda: self.win.go("backup")), button("Open SQL Workspace", lambda: self.win.go("sql"))]
        self.after_box = flow(self.b_wait, *self.b_good, self.b_edit, self.b_logs, self.b_help, button("Create another container", self._reset))
        self.stages_timer = QTimer(self)
        self.stages_timer.setInterval(500)
        self.stages_timer.timeout.connect(self._stages)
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
                if self.port.value() == self.port.minimum():     # what was typed while Docker answered is kept
                    self._suggest()
                if not self.mem.value():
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
        rows = sorted((r for r in self.images if r["oracle"] or self.all_images.isChecked()), key=lambda r: PREFERRED.index(r["ref"]) if r["ref"] in PREFERRED else len(PREFERRED))
        self.image_table.set_rows(rows)
        self.q_image.clear()
        for r in rows:
            self.q_image.addItem(f"{r['ref']}   ({r['oracle'] or '?'}, {r['size']})", r["ref"])
        self.q_none.setVisible(not rows), self.q_image.setEnabled(bool(rows))
        if self.image.text():
            self._sync_image(self.image.text())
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
        self.fact_text.setText("Reading the image…"), self.q_facts.setText(t("Reading the image…"))

        def show(f):
            if self.image.text().strip() != f.ref:
                return
            self.facts = f
            self._architecture(f.architecture)
            self.kind.setCurrentIndex(self.kind.findData(f.profile))
            if f.version:
                self.version.setCurrentText(f.version)
            self.fact_text.setText(f"{'Verified' if f.verified else 'Not verified'}: {f.detail} "
                                   + (f"Oracle {f.full_version}. " if f.full_version else "Check the Oracle version yourself. ")
                                   + (f"Supported settings: {', '.join(x for x in f.variables if x.startswith(('ORACLE_', 'DB_')) and x not in ('ORACLE_BASE', 'ORACLE_HOME'))}." if f.verified else ""))
            self.q_facts.setText(f"{'✓ ' if f.verified else '⚠ '}Oracle {f.full_version or f.version or '?'}. {f.detail}")
            self._profile_changed()

        def fail(e):
            self.q_facts.setText(t("This image could not be read."))
            self.fact_text.setText("This image is not on this computer. Import or pull it first." if "No such image" in str(e) or "not found" in str(e).lower() else str(e))
        self.run(lambda: cs.probe_image(self.ctx.docker, image_ref(ref)), show, fail)

    def _architecture(self, image):
        docker = self.info.get("arch", "")
        other = bool(image and docker and image != docker)
        self.emulate.setVisible(other), self.emulate_note.setVisible(other)
        if not other:
            self.emulate.setChecked(False)
        else:
            self.emulate_note.setText(f"This image is made for {cs.ARCH_NAMES.get(image, image)}, but Docker on this computer runs on {cs.ARCH_NAMES.get(docker, docker)}. Oracle can fail to start or crash "
                                      "with emulation. A better way is an image for this processor, or a connection to a database on another computer.")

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
            self.dump_folder.setText(system.current.dump_folder(self.name.text()))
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
        for w in (self.port_note, self.q_note):
            w.setText(f"Port {p} is {used or 'free'}.")
            tint(w, "error" if used else "ok")

    def _disk(self, text):
        import shutil
        try:
            self.disk.setText(f"{format_bytes(shutil.disk_usage(system.current.disk_of(Path(text))).free)} free on {system.current.disk_of(Path(text))}" if Path(text).is_absolute() else "")
        except OSError:
            self.disk.setText("This drive is not available.")

    def _recommend(self):
        h, p = host_resources(), PROFILES[self.kind.currentData()]
        r = cs.recommend_resources(self.info.get("memory", 0), self.info.get("cpus", 0), h["ram_total"], h["ram_free"], p.min_memory)
        self.mem.setValue(r["memory"] / GB), self.cpus.setValue(r["cpus"])
        size = lambda n: "not measured" if n is None else format_bytes(n)
        self.res.setText(f"This computer: {size(h['ram_total'])} RAM ({size(h['ram_free'])} free), {h['cpus']} logical CPUs.\n"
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
            raise ValueError(system.words("More ports: use one 'Windows port:container port' per line."))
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
            health_interval=self.health.value(), arguments=self.args.text().split(),
            emulate=self.facts.architecture if self.facts and self.emulate.isChecked() else "")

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
            p = QFileDialog.getSaveFileName(self, "Export", f"{s.name}.{kind}", {"ps1": "PowerShell (*.ps1)", "sh": "Shell script (*.sh)"}.get(kind, "Docker Compose (*.yml)"))[0]
            if p:   # PowerShell 5 needs the BOM to read Khmer folder names
                Path(p).write_text(cs.compose_yaml(s) if kind == "yml" else cs.shell_script(s), encoding="utf-8-sig" if kind == "ps1" else "utf-8")
                toast(self, f"Saved {p}", "success")
        self.guard(go)

    # ---- navigation
    def _show(self, i):
        self.stack.setCurrentIndex(i)
        self.message.setText("")
        self._mark(i)
        self.steps.setCurrentRow(i)
        self.back.setEnabled(0 < i < 8)
        self.next.setVisible(i < 8)
        self.next.setText(t("Create container" if i == 7 else "Next"))
        self.next.setEnabled(True)

    def _mark(self, i):
        for n in range(len(TITLES)):
            it = self.steps.item(n)
            it.setText(f"  {'✓' if n < i else n + 1}   {t(TITLES[n])}")
            it.setForeground(QColor(C["ok"] if n < i else C["text"] if n == i else C["muted"]))
            it.setBackground(QColor(C["sel"]) if n == i else QBrush())
            font = it.font()
            font.setBold(n == i)
            it.setFont(font)

    def _jump(self, item):
        """Go back to a finished step. Going forward needs Next, which checks each step."""
        n = self.steps.row(item)
        if n < self.stack.currentIndex() < 8:
            self._show(n)

    def _go(self, i):
        if i >= 0:
            self._show(i)

    def _next(self):
        if self.is_quick:
            return self._review_quick()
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
        self.made, facts, name = s, self.facts, f"Oracle {s.version} - {s.name}"
        self._watch(self.ctx.jobs.submit(f"Create {s.name}", "container creation", lambda j: pv.provision(
            j, self.ctx.docker, s, facts, lambda prof: self.ctx.register_profile(name, prof))))

    def _watch(self, job):
        self.after_box.hide(), self.verdict.setText("")
        self.panel.watch(job)
        self.stages_timer.start()
        self._stages()

    def _again(self):
        """The container exists: wait for it and test it, without creating anything."""
        s, old = self.made, self.panel.job
        name = old.meta.get("profile_name") or ""

        def keep(prof):
            if not name or name not in self.ctx.config.get_all_profiles():
                return self.ctx.register_profile(f"Oracle {s.version} - {s.name}", prof)
            return name       # saved the first time; a password corrected since then is not overwritten
        self._watch(self.ctx.jobs.submit(f"Test {s.name}", "container test", lambda j: pv.follow_up(j, self.ctx.docker, self._corrected(s, name), keep)))

    def _corrected(self, s, name):
        """Use the password of the saved connection, in case the user corrected it there."""
        from dataclasses import replace
        saved = (self.ctx.config.get_profile(name) or {}).get("password") if name else ""
        return replace(s, password=saved or s.password)

    def _stages(self):
        job = self.panel.job
        if not job:
            return
        done = job.meta.get("stages") or {}
        self.progress.setText("     ".join(f"{'✓' if done.get(k) else '○'} {t(words)}" for k, words in pv.STAGES))
        if not job.active:
            self.stages_timer.stop()

    def _edit_connection(self):
        name = self.panel.job.meta.get("profile_name") if self.panel.job else ""
        if name in self.ctx.config.get_all_profiles():
            self.ctx.profiles.switch_profile(name)
            self.win.reload_profiles()
        self.win.go("connections")

    def _logs(self):
        from app.ui.pages.docker_pages import LogWindow
        if self.made:
            LogWindow(self, self.made.name)

    def _finished(self, job):
        self._stages()
        done, saved = job.meta.get("stages") or {}, job.meta.get("profile_name")
        ready = bool(done.get("login")) and job.state.startswith("Completed")
        self.after_box.show()
        for b in self.b_good:
            b.setVisible(ready)
        self.b_wait.setVisible(not ready and bool(done.get("created")))
        self.b_edit.setVisible(bool(saved)), self.b_logs.setVisible(bool(done.get("created"))), self.b_help.setVisible(not ready)
        if ready:
            self.verdict.setText(t("The database is ready to use."))
            tint(self.verdict, "ok")
            self.ctx.profiles.switch_profile(saved)
            self.win.reload_profiles()
            toast(self, f"The database is ready. Connection '{saved}' was saved and is active.", "success")
        elif done.get("pdb"):
            self.verdict.setText(system.words("The database is open, but the login from Windows ") + ("failed. Correct the connection, then test again." if job.error else "was not tested, because no password was given."))
            tint(self.verdict, "warning")
        elif done.get("created"):
            self.verdict.setText("The container exists, but the database is not ready. Nothing was removed.")
            tint(self.verdict, "warning")
        else:
            self.verdict.setText("The container was not created.")
            tint(self.verdict, "error")

    def _reset(self):
        self.password.clear(), self.password2.clear()
        self.quick_review = False
        self._show(0)
        self._mode(True)
