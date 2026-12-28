"""First start: what do you want to do, and a list that shows only what was really checked."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from app import APP_NAME
from app.services import oracle_service as ora
from app.ui.i18n import t
from app.ui.pages.dashboard import Reflow
from app.ui.theme import bind, icon, tint
from app.ui.widgets import Card, Page, button, label, row, scroll

# key, text, button, page, arguments
STEPS = (("docker", "Docker is running", "Docker Status", "engine", {}), ("image", "An Oracle image is on this computer", "Images", "images", {}),
         ("container", "An Oracle container exists", "Create Container", "create", {}), ("login", "Login to the active database works", "Connections", "connections", {}),
         ("query", "A query was run in the SQL Workspace", "SQL Workspace", "sql", {}), ("backup", "The guide about backups was opened", "Read it", "guide", {"topic": "backup"}))


def measure(ctx) -> dict:
    """{step: (True, False or None = not needed, detail)}. Reads only; a password that is missing or was refused is not tried."""
    out = {}
    e = ctx.docker.engine_info()
    prof = ctx.profile()
    remote = not e["running"] and not (prof.get("container") or "").strip()
    out["docker"] = (True, f"Version {e['version']}") if e["running"] else (None if remote else False, "Not needed for a database on a server" if remote else e["error"])
    if e["running"]:
        images = [i["ref"] for i in ctx.docker.images() if i["oracle"]]
        boxes = [c["name"] for c in ctx.docker.containers() if c["oracle"]]
        out["image"] = (bool(images), ", ".join(images[:3]) or "None was found")
        out["container"] = (bool(boxes), ", ".join(boxes[:3]) or "None was found")
    else:
        out["image"] = out["container"] = (None if remote else False, "Not needed for a database on a server" if remote else "Docker must run first")
    if not prof.get("password"):
        out["login"] = (False, f"No password is saved for '{prof['name']}'")
    else:
        try:
            info = ora.check(prof)
            out["login"] = (True, f"{prof['name']}: Oracle {info['version']}, {(info['open_mode'] or '').lower()}")
        except (ora.OracleError, ValueError) as x:
            out["login"] = (False, str(x).splitlines()[0])
    done = ctx.settings["onboarding"] or {}
    out["query"] = (bool(done.get("query")), "")
    out["backup"] = ("backup" in (ctx.settings["guide"] or {}).get("recent", []) or any(j["kind"] == "backup" and j["state"].startswith("Completed") for j in ctx.store.jobs(200)), "")
    return out


class StartPage(Page):
    title, subtitle = "Getting Started", f"Welcome to {APP_NAME}"

    def build(self):
        self.action("Check again", self.refresh, icon_name="refresh")
        self.action("Skip, open the dashboard", lambda: self.win.go("dashboard"))
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(14)
        v.addWidget(label("What do you want to do?", "heading"))
        v.addWidget(Reflow([self._tile(*x) for x in (
            ("Create a new Oracle container", "A database in Docker on this computer", "add", "create"), ("Connect to an existing database", "On this computer or on a server", "plug", "connections"),
            ("Explore the program", "Look around. Nothing is changed", "dashboard", "dashboard"), ("Read the User Guide", "Step by step, also without internet", "help", "guide"))], 300, (1, 2)))
        c = Card("Checklist")
        c.add(label("Only what was really checked is marked as done.", "muted", True))
        self.rows = {}
        for key, text, name, page, args in STEPS:
            line = QWidget()
            h = QHBoxLayout(line)
            h.setContentsMargins(0, 2, 0, 2)
            sign, detail = label("…"), label("", "muted", True)
            sign.setFixedWidth(24)
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(label(text)), col.addWidget(detail)
            h.addWidget(sign, 0, Qt.AlignTop), h.addLayout(col, 1)
            go = button(name, lambda page=page, args=args: self.win.go(page, **args))
            go.setProperty("small", True)
            h.addWidget(go)
            self.rows[key] = (sign, detail)
            c.add(line)
        v.addWidget(c)
        v.addWidget(label("You find this page again under Help and Support.", "muted"))
        v.addStretch(1)
        self.add(scroll(inner), 1)

    def _tile(self, title, text, icon_name, page):
        b = button("", lambda: self.win.go(page), "tile")
        b.setAccessibleName(title)
        h = QHBoxLayout(b)
        h.setContentsMargins(16, 10, 16, 10)
        pic = label("")
        bind(pic, lambda: pic.setPixmap(icon(icon_name, "accent").pixmap(QSize(24, 24))))
        h.addWidget(pic)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(title, "heading")), col.addWidget(label(text, "muted"))
        h.addLayout(col, 1)
        for w in b.findChildren(QWidget):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        return b

    def on_show(self, **kw):
        self.refresh()

    def refresh(self):
        def show(found):
            for key, (ok, detail) in found.items():
                sign, text = self.rows[key]
                sign.setText("✓" if ok else "–" if ok is None else "○")
                sign.setAccessibleName(t("Done") if ok else t("Not needed") if ok is None else t("Not done"))
                tint(sign, "ok" if ok else "muted")
                text.setText(t(detail))
                text.setVisible(bool(detail))
        self.run(lambda: measure(self.ctx), show)
