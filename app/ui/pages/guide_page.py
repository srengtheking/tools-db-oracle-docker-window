"""Help Center: the user guide without a network connection. The texts are Markdown files, see app/services/guide.py."""

import html

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QLineEdit, QListWidget, QListWidgetItem, QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from app import system
from app.services import guide
from app.ui import i18n, theme
from app.ui.i18n import t
from app.ui.theme import C, T, bind, icon
from app.ui.widgets import Page, button, combo, label, row, toast

RECENT = 6


class QtStyle(guide.Style):
    """HTML for Qt's text view, which knows only simple CSS: boxes are tables."""

    def __init__(self, lang, width, shown_os):
        super().__init__(lang)
        self.width, self.shown_os = width, shown_os

    def _box(self, inner, fill, edge):
        return (f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:8px; margin-bottom:10px;"><tr><td width="4" bgcolor="{edge}"></td>'
                f'<td bgcolor="{fill}" style="padding:10px;">{inner}</td></tr></table>')

    def heading(self, level, anchor, text):
        return f'<a name="{anchor}"></a><h{level}>{text}</h{level}>'

    def code(self, language, text):
        body = html.escape(text).replace("\n", "<br>").replace("  ", "&nbsp; ")
        copy = f'<a href="copy:{len(self.codes) - 1}">{t("Copy")}</a>'
        return self._box(f'<table width="100%"><tr><td class="mono">{body}</td><td align="right" valign="top" width="60">{copy}</td></tr></table>', C["input"], C["border"])

    def note(self, kind, title, inner):
        edge = C["warning"] if kind == "WARNING" else C["ok"] if kind == "TIP" else C["accent"]
        return self._box(f'<b style="color:{edge};">{title}</b>{inner}', theme.mix(C["card"], edge, .1), edge)

    def only(self, name, inner):
        return inner if self.shown_os in (name, "") else ""

    def image(self, src, alt):
        size = QImage(str(guide.folder() / "images" / src)).size()
        if size.isEmpty():
            return ""
        return f'<p style="line-height:100%;"><img src="{html.escape(src)}" width="{min(self.width, size.width())}"></p><p class="small">{alt}</p>'

    def table(self, head, rows):
        cell = f'style="padding:7px; border-bottom:1px solid {C["line"]};"'
        return (f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:6px; margin-bottom:12px; border-collapse:collapse;"><tr bgcolor="{C["input"]}">'
                + "".join(f'<td {cell}><b>{c}</b></td>' for c in head) + "</tr>" + "".join("<tr>" + "".join(f"<td {cell}>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")


class _View(QTextBrowser):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setOpenLinks(False)
        self.setSearchPaths([str(guide.folder() / "images")])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.page.resized()


class GuidePage(Page):
    title, subtitle = "User Guide", "Works without an internet connection"

    def build(self):
        self.topic, self.style_, self._width, self._show_os = None, None, 0, system.guide_os
        self.state = {"bookmarks": [], "recent": [], "last": "", "at": 0, **(self.ctx.settings["guide"] or {})}
        self.open_b = self.action("Open this feature", self._open_feature, "primary", "right")
        self.mark_b = self.action("Bookmark", self._bookmark, icon_name="bookmark")
        split = self.split = QSplitter()

        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 6, 0)
        self.find = QLineEdit()
        self.find.setPlaceholderText(t("Search, or an error such as ORA-01017"))
        self.find.setClearButtonEnabled(True)
        self.find.returnPressed.connect(self._first_hit)
        self.wait = QTimer(self, singleShot=True, interval=150)
        self.wait.timeout.connect(self._search)
        self.find.textChanged.connect(lambda _: self.wait.start())
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setAccessibleName("Guide topics")
        self.tree.itemClicked.connect(self._clicked), self.tree.itemActivated.connect(self._clicked)
        self.hits = QListWidget()
        self.hits.setWordWrap(True)
        self.hits.setAccessibleName("Search results")
        self.hits.itemClicked.connect(lambda it: self.show_topic(it.data(Qt.UserRole))), self.hits.itemActivated.connect(lambda it: self.show_topic(it.data(Qt.UserRole)))
        self.hits.hide()
        self.none = label("Nothing was found. Try one word, or the number of the error.", "muted", True)
        self.none.hide()
        for w in (self.find, self.none, self.hits, self.tree):
            v.addWidget(w, int(w in (self.hits, self.tree)))

        middle = QWidget()
        m = QVBoxLayout(middle)
        m.setContentsMargins(6, 0, 6, 0)
        self.crumbs = label("", "muted")
        self.os = combo([("Windows", "windows"), ("macOS", "macos"), (t("All systems"), "")], self._show_os)
        self.os.setToolTip(t("Show the instructions for this system"))
        self.os.currentIndexChanged.connect(lambda _: (setattr(self, "_show_os", self.os.currentData()), self._render(keep=True)))
        m.addLayout(row(self.crumbs, None, self.os, stretch=False))
        self.view = _View(self)
        self.view.anchorClicked.connect(self._link)
        m.addWidget(self.view, 1)
        self.prev, self.nxt = button("Previous", lambda: self._step(0)), button("Next", lambda: self._step(1))
        m.addLayout(row(self.prev, None, self.nxt, stretch=False))

        self.right = QWidget()
        r = QVBoxLayout(self.right)
        r.setContentsMargins(6, 0, 0, 0)
        self.here, self.related = QListWidget(), QListWidget()
        self.here.itemClicked.connect(lambda it: self.view.scrollToAnchor(it.data(Qt.UserRole))), self.here.itemActivated.connect(lambda it: self.view.scrollToAnchor(it.data(Qt.UserRole)))
        self.related.itemClicked.connect(lambda it: self.show_topic(it.data(Qt.UserRole))), self.related.itemActivated.connect(lambda it: self.show_topic(it.data(Qt.UserRole)))
        for name, w in (("On this page", self.here), ("Related guides", self.related)):
            w.setAccessibleName(name), w.setWordWrap(True)
            r.addWidget(label(name, "heading")), r.addWidget(w, 1)
        for w in (left, middle, self.right):
            split.addWidget(w)
            split.setCollapsible(split.indexOf(w), False)
        left.setMinimumWidth(210), middle.setMinimumWidth(380), self.right.setMinimumWidth(170)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 640, 210])
        self.add(split, 1)

        self.slow = QTimer(self, singleShot=True, interval=120)
        self.slow.timeout.connect(lambda: self._render(keep=True))
        for keys, fn in (("Ctrl+F", lambda: (self.find.setFocus(), self.find.selectAll())), ("Alt+Left", lambda: self._step(0)), ("Alt+Right", lambda: self._step(1))):
            QShortcut(QKeySequence(keys), self, activated=fn, context=Qt.WidgetWithChildrenShortcut)
        self.lib = guide.library(i18n.LANG)
        self._fill()
        bind(self, lambda: self._render(keep=True))

    # ---- opening
    def on_show(self, topic="", context="", **kw):
        """topic = this one. context = the page the user came from. Neither: go on reading."""
        if self.lib.lang != i18n.LANG:
            self.lib = guide.library(i18n.LANG)
            self._fill()
            self._search()
            self._render(keep=True)
        if context and not topic:
            topic = getattr(self.lib.for_page(context), "id", "")
        if topic in self.lib.topics:
            return self.show_topic(topic)
        if not self.topic:
            last, at = self.state["last"], self.state["at"]
            self.show_topic(last if last in self.lib.topics else "welcome")
            if last:
                QTimer.singleShot(0, lambda: self.view.verticalScrollBar().setValue(at))

    def hideEvent(self, e):
        self._remember()
        super().hideEvent(e)

    def _remember(self):
        if self.topic:
            now = {**self.state, "last": self.topic.id, "at": self.view.verticalScrollBar().value()}
            if now != self.ctx.settings["guide"]:
                self.state = now
                self.ctx.settings.set("guide", dict(now))

    def show_topic(self, key):
        key, _, anchor = key.partition("#")
        self.topic = self.lib[key]
        self.state["recent"] = ([key] + [x for x in self.state["recent"] if x != key])[:RECENT]
        self._render()
        self._fill()
        self._remember()
        if anchor:
            self.view.scrollToAnchor(anchor)

    # ---- the three parts
    def _fill(self):
        """The list of topics, with bookmarks and what was read last."""
        closed = {self.tree.topLevelItem(i).data(0, Qt.UserRole + 1) for i in range(self.tree.topLevelItemCount()) if not self.tree.topLevelItem(i).isExpanded()} if self.tree.topLevelItemCount() else {"recent"}
        self.tree.clear()
        own = [("marks", t("Bookmarks"), [self.lib[x] for x in self.state["bookmarks"] if x in self.lib.topics]),
               ("recent", t("Recently viewed"), [self.lib[x] for x in self.state["recent"] if x in self.lib.topics])]
        for key, name, topics in own + self.lib.categories():
            if not topics:
                continue
            head = QTreeWidgetItem(self.tree, [name])
            head.setData(0, Qt.UserRole + 1, key)
            font = head.font(0)
            font.setBold(True)
            head.setFont(0, font)
            for x in topics:
                it = QTreeWidgetItem(head, [x.title])
                it.setData(0, Qt.UserRole, x.id), it.setToolTip(0, x.summary or x.title)
                if self.topic and x.id == self.topic.id and key not in ("marks", "recent"):
                    self.tree.setCurrentItem(it)
            head.setExpanded(key not in closed)
        if self.tree.currentItem():
            self.tree.scrollToItem(self.tree.currentItem())

    def _render(self, keep=False):
        x = self.topic
        if not x:
            return
        x = self.topic = self.lib[x.id]
        bar, at = self.view.verticalScrollBar(), self.view.verticalScrollBar().value()
        self._width = max(240, self.view.viewport().width() - 40)
        s = self.style_ = QtStyle(x.lang, self._width, self._show_os)
        body = guide.render(x.body, s)
        extra = f'<p class="small">{t("This topic is not translated yet.")}</p>' if x.lang != self.lib.lang else ""
        f = T["f"]
        self.view.document().setDefaultStyleSheet(
            f'body {{ color:{C["text"]}; }} a {{ color:{C["accent"]}; text-decoration:none; }} h1 {{ font-size:{f + 9}px; margin-top:4px; margin-bottom:4px; }} '
            f'h2 {{ font-size:{f + 4}px; margin-top:20px; margin-bottom:6px; }} h3 {{ font-size:{f + 2}px; }} p, li {{ line-height:145%; margin-bottom:6px; }} .lead {{ color:{C["muted"]}; font-size:{f + 1}px; }} '
            f'.small {{ color:{C["muted"]}; font-size:{f - 1}px; }} code, .mono {{ font-family:{T["mono"]}; font-size:{f}px; }}')
        self.view.document().setDocumentMargin(14)
        self.view.setHtml(f'<body><h1>{html.escape(x.title)}</h1><p class="lead">{html.escape(x.summary)}</p>{extra}{body}</body>')
        self.crumbs.setText(f"{t('User Guide')}  ›  {self.lib.category(x.category)}  ›  {x.title}")
        self.os.setVisible("\n::: " in "\n" + x.body)
        before, after = self.lib.beside(x.id)
        for b, other, sign in ((self.prev, before, "‹  {}"), (self.nxt, after, "{}  ›")):
            b.setVisible(bool(other))
            b.setText(sign.format(other.title) if other else "")
        self.open_b.setVisible(bool(x.open))
        marked = x.id in self.state["bookmarks"]
        self.mark_b.setText(t("Remove bookmark" if marked else "Bookmark"))
        self._list(self.here, x.headings)
        self._list(self.related, [(k, self.lib[k].title) for k in x.related])
        bar.setValue(at if keep else 0)

    @staticmethod
    def _list(w, items):
        w.clear()
        for key, text in items:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            w.addItem(it)

    def resized(self):
        """Pictures get the width of the text. Nothing is drawn again while the window is still being dragged."""
        if self.topic and abs(max(240, self.view.viewport().width() - 40) - self._width) > 24:
            self.slow.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.right.setVisible(self.width() > 940)

    # ---- searching and moving
    def _search(self):
        text = self.find.text().strip()
        found = self.lib.search(text) if text else []
        self.hits.clear()
        for x, part in found:
            it = QListWidgetItem(f"{x.title}\n{part[:90]}")
            it.setData(Qt.UserRole, x.id)
            it.setSizeHint(QSize(100, 3 * T["f"] + 32))
            self.hits.addItem(it)
        self.hits.setVisible(bool(found))
        self.tree.setVisible(not text)
        self.none.setVisible(bool(text) and not found)

    def _first_hit(self):
        self.wait.stop()
        self._search()
        if self.hits.count():
            self.hits.setCurrentRow(0)
            self.show_topic(self.hits.item(0).data(Qt.UserRole))

    def _clicked(self, it, _=0):
        if it.data(0, Qt.UserRole):
            self.show_topic(it.data(0, Qt.UserRole))
        else:
            it.setExpanded(not it.isExpanded())

    def _step(self, i):
        other = self.topic and self.lib.beside(self.topic.id)[i]
        if other:
            self.show_topic(other.id)

    def _link(self, url: QUrl):
        text = url.toString()
        if text.startswith("copy:"):
            QApplication.clipboard().setText(self.style_.codes[int(text[5:])])
            toast(self, "Copied.")
        elif url.scheme() == "https":
            QDesktopServices.openUrl(url)
        elif text.split("#")[0] in self.lib.topics:
            self.show_topic(text)

    def _bookmark(self):
        marks = self.state["bookmarks"]
        marks.remove(self.topic.id) if self.topic.id in marks else marks.append(self.topic.id)
        self._remember_marks()

    def _remember_marks(self):
        self.ctx.settings.set("guide", dict(self.state))
        self._fill()
        self._render(keep=True)

    def _open_feature(self):
        """Only opens the page. Nothing is started there."""
        self.win.go(self.topic.open)
