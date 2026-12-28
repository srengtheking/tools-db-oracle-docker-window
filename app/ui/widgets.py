"""Shared building blocks: background calls, tables, forms, dialogs, toasts, log view."""

import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from PySide6.QtCore import QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)
from shiboken6 import isValid

from app import system
from app.logger import logger
from app.ui.i18n import t
from app.ui import theme
from app.ui.glass import GlassFrame
from app.ui.theme import C, bind, dress, icon, status_color, tint


# ---- background calls --------------------------------------------------

class _Signals(QObject):
    done = Signal(object, object)


class _Task(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, _Signals()

    def run(self):
        try:
            result, error = self.fn(), None
        except Exception as e:
            result, error = None, e
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:
            pass   # the window is gone


_running = set()


def run_async(owner: QWidget, fn: Callable[[], Any], ok: Callable[[Any], None] = None, fail: Callable[[Exception], None] = None):
    """Run fn on a worker thread, then ok(result) or fail(error) on the UI thread, unless owner was closed."""
    task = _Task(fn)
    _running.add(task)

    def finish(result, error):
        _running.discard(task)
        if not isValid(owner):
            return
        if error is None:
            if ok:
                ok(result)
        else:
            logger.error(f"{type(error).__name__}: {error}")
            (fail or (lambda e: toast(owner, str(e), "error")))(error)

    task.signals.done.connect(finish, Qt.QueuedConnection)
    QThreadPool.globalInstance().start(task)


# ---- small helpers -----------------------------------------------------

def label(text: str = "", role: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(t(text))
    w.setTextFormat(Qt.PlainText)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def button(text: str, on_click=None, kind: str = "", icon_name: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(t(text))
    if kind:
        b.setProperty("kind", kind)
    if icon_name:
        bind(b, lambda: b.setIcon(icon(icon_name, "#FFFFFF" if kind == "primary" else "accent")))
    if on_click:
        b.clicked.connect(lambda *_: on_click())
    if tip:
        b.setToolTip(t(tip))
    return b


class _FlowLayout(QLayout):
    """Places widgets side by side and starts a new line when the width is used up."""
    def __init__(self, gap: int = 6):
        super().__init__()
        self._items, self._gap = [], gap
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        return size

    def _place(self, rect, move):
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            if it.isEmpty():
                continue
            size = it.sizeHint()
            if x > rect.x() and x + size.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + self._gap, 0
            if move:
                it.setGeometry(QRect(QPoint(x, y), size))
            x, line = x + size.width() + self._gap, max(line, size.height())
        return y + line - rect.y()


def flow(*widgets) -> QWidget:
    """A line of buttons that wraps on narrow windows, so nothing has to hide in a menu."""
    w = QWidget()
    box = _FlowLayout()
    w.setLayout(box)
    p = w.sizePolicy()
    p.setHeightForWidth(True)
    w.setSizePolicy(p)
    for x in widgets:
        box.addWidget(x)
    return w


def combo(items: Sequence, current: Any = None) -> QComboBox:
    """items: strings, or (text, value) pairs"""
    c = QComboBox()
    for it in items:
        c.addItem(*(it if isinstance(it, tuple) else (it, it)))
    if current is not None:
        i = c.findData(current)
        c.setCurrentIndex(i if i >= 0 else 0)
    c.setMinimumWidth(150)
    c.setMinimumContentsLength(10)
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    return c


def row(*widgets, stretch: bool = True, spacing: int = 8) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(spacing)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, QWidget):
            h.addWidget(w)
        else:
            h.addLayout(w)
    if stretch:
        h.addStretch(1)
    return h


class Card(GlassFrame):
    def __init__(self, title: str = ""):
        super().__init__()
        self.setObjectName("card")
        self.box = QVBoxLayout(self)
        self.box.setSpacing(12)
        self._outer = self.box
        bind(self, self._pad)
        if title:
            self.box.addWidget(label(title, "heading"))

    def _pad(self):
        self._outer.setContentsMargins(*theme.T["card_pad"])

    def add(self, item):
        self.box.addWidget(item) if isinstance(item, QWidget) else self.box.addLayout(item)
        return item


class Section(Card):
    """Card whose content is hidden until its title is clicked. For options most people never need."""
    def __init__(self, title: str, hint: str = "", opened: bool = False):
        super().__init__()
        self.head = QPushButton(t(title))
        self.head.setObjectName("section")
        self.head.setCheckable(True)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.toggled.connect(self._toggled)
        self.hint = label(hint, "muted")
        self.box.addLayout(row(self.head, None, self.hint, stretch=False))
        self.inner = QWidget()
        self.inner.setObjectName("scrollbody")
        self.box.addWidget(self.inner)
        self.box = QVBoxLayout(self.inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(12)
        self.head.setChecked(opened)
        bind(self, lambda: self._toggled(self.head.isChecked()))

    def _toggled(self, on):
        self.head.setIcon(icon("down" if on else "right"))
        self.inner.setVisible(on)
        self.hint.setVisible(not on)


class EmptyState(QWidget):
    """Shown in place of a page that has nothing to work with: what is wrong, and the button that fixes it."""
    def __init__(self, icon_name: str = "plug"):
        super().__init__()
        v = QVBoxLayout(self)
        v.setSpacing(10)
        pic = QLabel()
        bind(pic, lambda: pic.setPixmap(icon(icon_name, "accent", 44).pixmap(44, 44)))
        self.head, self.text = label("", "title"), label("", "muted", True)
        for w in (pic, self.head, self.text):
            w.setAlignment(Qt.AlignCenter)
        self.text.setFixedWidth(500)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        v.addStretch(2), v.addWidget(pic), v.addWidget(self.head), v.addWidget(self.text, 0, Qt.AlignHCenter)
        v.addSpacing(6)
        v.addLayout(row(None, self.buttons, None, stretch=False))
        v.addStretch(3)

    def show_(self, title: str, text: str):
        self.head.setText(t(title)), self.text.setText(text)
        self.text.ensurePolished()
        self.text.setFixedHeight(self.text.heightForWidth(500) + 4)


class PasswordEdit(QLineEdit):
    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setEchoMode(QLineEdit.Password)
        a = self.addAction(icon("eye"), QLineEdit.TrailingPosition)
        bind(self, lambda: a.setIcon(icon("eye")))
        a.setToolTip("Show or hide the password")
        a.triggered.connect(lambda: self.setEchoMode(QLineEdit.Normal if self.echoMode() == QLineEdit.Password else QLineEdit.Password))


class PathEdit(QWidget):
    """Text field with a Browse button. mode: folder | open | save"""
    changed = Signal(str)

    def __init__(self, text: str = "", mode: str = "folder", filter_: str = "", placeholder: str = ""):
        super().__init__()
        self.mode, self.filter = mode, filter_
        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText(placeholder)
        self.edit.textChanged.connect(self.changed)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.edit, 1)
        h.addWidget(button("Browse", self._browse))

    def _browse(self):
        if self.mode == "folder":
            p = QFileDialog.getExistingDirectory(self, "Choose a folder", self.text())
        elif self.mode == "open":
            p = QFileDialog.getOpenFileName(self, "Choose a file", self.text(), self.filter)[0]
        else:
            p = QFileDialog.getSaveFileName(self, "Save as", self.text(), self.filter)[0]
        if p:
            self.edit.setText(os.path.normpath(p))

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, text: str):
        self.edit.setText(text)


def form(*rows) -> QFormLayout:
    f = QFormLayout()
    f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    f.setHorizontalSpacing(18)
    f.setVerticalSpacing(9)
    for r in rows:
        if isinstance(r, tuple):
            f.addRow(label(r[0], "muted"), r[1])
        else:
            f.addRow(r)
    return f


def scroll(inner: QWidget) -> QScrollArea:
    a = QScrollArea()
    a.setWidgetResizable(True)
    inner.setObjectName("scrollbody")
    a.setWidget(inner)
    a.viewport().setAutoFillBackground(False)
    inner.setAutoFillBackground(False)
    return a


def with_actions(inner: QWidget, *buttons) -> QWidget:
    """A scrolling form with its buttons always in view below it."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(12)
    v.addWidget(scroll(inner), 1), v.addLayout(row(*buttons, stretch=None not in buttons))
    return w


# ---- table -------------------------------------------------------------

class _Item(QTableWidgetItem):
    """Sorts by the raw value, not by the text on screen."""
    def __lt__(self, other):
        a, b = self.data(Qt.UserRole), other.data(Qt.UserRole)
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class DataTable(QWidget):
    """
    columns: (title, key) or (title, key, formatter). Rows are dictionaries.
    fit: the first column takes the free width, so a narrow table never scrolls sideways.
    Keys listed in status_keys are coloured by their meaning (and always keep their text).
    """
    activated = Signal(dict)
    selected = Signal()

    def __init__(self, columns: Sequence, search: bool = True, empty: str = "Nothing to show yet.", status_keys: Sequence[str] = (),
                 multi: bool = False, fit: bool = False):
        super().__init__()
        self.columns, self.status_keys, self.data = [tuple(c) + (None,) * (3 - len(c)) for c in columns], set(status_keys), []
        self.menu_builder: Optional[Callable[[QMenu, dict], None]] = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(t("Search"))
        self.filter.setClearButtonEnabled(True)
        self.filter.setMaximumWidth(320)
        self.filter.textChanged.connect(self._apply_filter)
        self.bar = QHBoxLayout()
        self.bar.addWidget(self.filter)
        self.bar.setSpacing(8)
        self.bar.addStretch(1)
        self.search, self._needs = search, []
        self.filter.hide()   # appears when the list is long enough to need it
        v.setSpacing(10)
        v.addLayout(self.bar)
        self.table = QTableWidget(0, len(self.columns))
        self.table.setHorizontalHeaderLabels([t(c[0]) for c in self.columns])
        self.table.verticalHeader().hide()
        bind(self, self._look)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection if multi else QAbstractItemView.SingleSelection)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Interactive)
        head.setStretchLastSection(not fit)
        if fit:
            head.setSectionResizeMode(QHeaderView.ResizeToContents)
            head.setSectionResizeMode(0, QHeaderView.Stretch)
        self.fit = fit
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setSortIndicatorClearable(True)
        head.setSortIndicator(-1, Qt.AscendingOrder)  # keep the given order until a header is clicked
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.itemDoubleClicked.connect(lambda i: self.activated.emit(self._row_data(i.row())))
        self.table.itemSelectionChanged.connect(self.selected)
        self.table.itemSelectionChanged.connect(self._sync)
        v.addWidget(self.table, 1)
        self._empty_text = empty
        # "No users." would be a false statement before anything was read
        self.empty = label("Not loaded yet." if empty.startswith("No ") else empty, "muted", True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.empty.setParent(self.table.viewport())
        self.table.viewport().installEventFilter(self)
        self._sized = False
        self._fit()
        self._apply_filter()

    def _look(self):
        head = self.table.verticalHeader()
        if head.defaultSectionSize() != theme.T["row"]:
            head.setDefaultSectionSize(theme.T["row"])
            for i in range(self.table.rowCount()):
                self.table.setRowHeight(i, theme.T["row"])
        self.table.setShowGrid(theme.T["grid"])
        for j, (_, key, _) in enumerate(self.columns):
            if key in self.status_keys:
                for i in range(self.table.rowCount()):
                    it = self.table.item(i, j)
                    it.setForeground(QColor(status_color(str(it.data(Qt.UserRole)))))

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            self.empty.setGeometry(obj.rect().adjusted(16, 4, -16, -4))
        return False

    def tools(self, *widgets):
        """Put buttons at the right end of the bar above the table."""
        for w in widgets:
            self.bar.addWidget(w)

    def more(self, *buttons, when: Callable[[dict], bool] = None):
        """Less common actions for the selected row, in a wrapping line under the bar."""
        for b in buttons:
            b.setProperty("small", True)
        if not hasattr(self, "_more"):
            self._more = flow()
            self.layout().insertWidget(1, self._more)
        for b in buttons:
            self._more.layout().addWidget(b)
        self.needs(*buttons, when=when)

    def needs(self, *buttons, when: Callable[[dict], bool] = None):
        """These buttons work only while a row is selected, and only if when(row) is true."""
        self._needs += [(b, when) for b in buttons]
        self._sync()

    def _sync(self):
        r = self.current() if self._needs else None
        for b, when in self._needs:
            b.setEnabled(bool(r) and (when is None or bool(when(r))))

    def _fit(self):
        if self.fit:
            return
        self.table.resizeColumnsToContents()
        for j in range(len(self.columns)):
            self.table.setColumnWidth(j, min(460 if j == 0 else 340, max(80, self.table.columnWidth(j) + 12)))

    def set_rows(self, rows: List[Dict[str, Any]]):
        keep = {id_ for id_ in (self._key(r) for r in self.selection())}
        self.data = rows
        self.empty.setText(self._empty_text)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, (_, key, fmt) in enumerate(self.columns):
                raw = r.get(key)
                it = _Item(str(fmt(raw)) if fmt else ("" if raw is None else str(raw)))
                it.setData(Qt.UserRole, raw)
                if j == 0:
                    it.setData(Qt.UserRole + 1, i)
                if key in self.status_keys:
                    it.setForeground(QColor(status_color(str(raw))))
                if len(it.text()) > 30:
                    it.setToolTip(it.text())
                self.table.setItem(i, j, it)
        self.table.setSortingEnabled(True)
        if rows and not self._sized:
            self._sized = True
            self._fit()
        self.table.clearSelection()
        for i in range(self.table.rowCount()):
            if self._key(self._row_data(i)) in keep:
                self.table.selectRow(i)
        self._apply_filter()

    def _key(self, r: dict):
        return str(r.get(self.columns[0][1])) + str(r.get("id", ""))

    def _row_data(self, i: int) -> dict:
        return self.data[self.table.item(i, 0).data(Qt.UserRole + 1)]

    def _apply_filter(self):
        text, shown = self.filter.text().lower(), 0
        for i in range(self.table.rowCount()):
            hit = not text or any(text in (self.table.item(i, j).text().lower()) for j in range(len(self.columns)))
            self.table.setRowHidden(i, not hit)
            shown += hit
        self.empty.setVisible(shown == 0)
        if text and not shown:
            self.empty.setText(f"Nothing matches '{self.filter.text()}'.")
        elif self._sized or self.data:
            self.empty.setText(self._empty_text)
        if self.search:
            self.filter.setVisible(bool(text) or self.table.rowCount() > 8)
        self._sync()

    def selection(self) -> List[dict]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._row_data(i) for i in rows if not self.table.isRowHidden(i)]

    def current(self) -> Optional[dict]:
        s = self.selection()
        return s[0] if s else None

    def _menu(self, pos):
        item = self.table.itemAt(pos)
        if not item:
            return
        if not item.isSelected():
            self.table.selectRow(item.row())
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        if self.menu_builder:
            self.menu_builder(m, self._row_data(item.row()))
            m.addSeparator()
        m.addAction("Copy cell", lambda: QApplication.clipboard().setText(item.text()))
        m.exec(self.table.viewport().mapToGlobal(pos))


# ---- dialogs and messages ----------------------------------------------

def _box(parent, kind, title, text) -> QMessageBox:
    b = QMessageBox(parent.window() if parent else None)
    b.setIcon(kind)
    b.setWindowTitle(title)
    b.setTextFormat(Qt.PlainText)
    b.setText(system.words(logger.scrub(text)))
    dress(b)
    return b


def show_error(parent, text: str, title: str = "Something went wrong"):
    _box(parent, QMessageBox.Warning, title, text).exec()


def show_info(parent, text: str, title: str = "TUFU DB Tools"):
    _box(parent, QMessageBox.Information, title, text).exec()


def confirm(parent, title: str, text: str, action: str, danger: bool = False) -> bool:
    b = _box(parent, QMessageBox.Warning if danger else QMessageBox.Question, title, text)
    yes = b.addButton(action, QMessageBox.AcceptRole)
    yes.setProperty("kind", "danger" if danger else "primary")
    no = b.addButton(t("Cancel"), QMessageBox.RejectRole)
    b.setDefaultButton(no if danger else yes)
    b.setEscapeButton(no)
    b.exec()
    return b.clickedButton() is yes


def choose(parent, title: str, text: str, options: Sequence) -> Optional[str]:
    """options: (value, text, kind). Returns the chosen value, or None when the user cancels. Nothing is chosen by default."""
    b = _box(parent, QMessageBox.Warning, title, text)
    buttons = {}
    for value, words, kind in options:
        w = b.addButton(t(words), QMessageBox.ActionRole)
        w.setProperty("kind", kind)
        buttons[value] = w
    no = b.addButton(t("Cancel"), QMessageBox.RejectRole)
    b.setDefaultButton(no), b.setEscapeButton(no)
    b.exec()
    return next((v for v, w in buttons.items() if b.clickedButton() is w), None)


class Dialog(QDialog):
    """Dialog with a body and OK/Cancel. Override or pass accept_check to validate (return an error text to stay open)."""

    def __init__(self, parent, title: str, ok_text: str = "Save", kind: str = "primary", check: Callable[[], Optional[str]] = None, width: int = 520):
        super().__init__(parent.window() if parent else None)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        dress(self)
        self.check = check
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(12)
        outer.addWidget(label(title, "heading"))
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)
        self.error = label("", "error", True)
        self.error.hide()
        outer.addWidget(self.error)
        self.ok = button(ok_text, self._try, kind)
        self.ok.setDefault(True)
        self.buttons = row(None, button("Cancel", self.reject), self.ok, stretch=False)
        outer.addLayout(self.buttons)

    def _try(self):
        try:
            err = self.check() if self.check else None
        except ValueError as e:
            err = str(e)
        if err:
            self.error.setText(err)
            self.error.show()
        else:
            self.accept()


def confirm_typed(parent, title: str, text: str, word: str, action: str) -> bool:
    """For actions that destroy data: the exact name must be typed."""
    edit = QLineEdit()
    d = Dialog(parent, title, action, "danger", lambda: None if edit.text().strip() == word else f"Type {word} exactly to continue.")
    d.body.addWidget(label(text, "", True))
    d.body.addWidget(label(f"Type  {word}  to confirm:", "muted"))
    d.body.addWidget(edit)
    return d.exec() == QDialog.Accepted


def ask_text(parent, title: str, prompt: str, value: str = "", ok: str = "Save", check: Callable[[str], Any] = None) -> Optional[str]:
    edit = QLineEdit(value)

    def _check():
        if not edit.text().strip():
            return "Enter a value."
        if check:
            check(edit.text().strip())
    d = Dialog(parent, title, ok, check=_check)
    d.body.addWidget(label(prompt, "muted", True))
    d.body.addWidget(edit)
    edit.selectAll()
    return edit.text().strip() if d.exec() == QDialog.Accepted else None


def confirm_sql(parent, title: str, statements: Sequence[str], danger: bool = False) -> bool:
    """Shows the exact SQL (passwords hidden) before it runs."""
    d = Dialog(parent, title, "Run SQL", "danger" if danger else "primary", width=680)
    d.body.addWidget(label("This SQL will run on the active connection:", "muted"))
    view = LogView()
    view.setPlainText(logger.scrub(";\n".join(statements) + ";"))
    view.setMinimumHeight(150)
    d.body.addWidget(view)
    d.body.addWidget(label("These statements commit immediately and cannot be rolled back.", "warning"))
    return d.exec() == QDialog.Accepted


def text_dialog(parent, title: str, text: str, width: int = 860, height: int = 560):
    d = QDialog(parent.window())
    d.setWindowTitle(title)
    d.resize(width, height)
    dress(d)
    v = QVBoxLayout(d)
    view = LogView()
    view.setPlainText(logger.scrub(text))
    v.addWidget(view)
    v.addLayout(row(button("Copy", lambda: QApplication.clipboard().setText(view.toPlainText())), None, button("Close", d.accept), stretch=False))
    d.exec()


class Toast(QFrame):
    _open: List["Toast"] = []

    def __init__(self, window: QWidget, text: str, kind: str):
        super().__init__(window)
        self.setObjectName("toast")
        color = {"error": "error", "warning": "warning", "success": "ok"}.get(kind, "accent")
        self.setStyleSheet(theme.manager.css + f"#toast {{ border-color: {C[color]}; }}")
        h = QHBoxLayout(self)
        dot = QLabel()
        dot.setPixmap(icon({"error": "alert", "warning": "alert", "success": "check"}.get(kind, "info"), color).pixmap(18, 18))
        h.addWidget(dot, 0, Qt.AlignTop)
        msg = label(text if len(text) < 400 else text[:400] + "…", "", True)
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        msg.setFixedWidth(320)
        h.addWidget(msg)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip(t("Close"))
        close.clicked.connect(self._gone)
        h.addWidget(close, 0, Qt.AlignTop)
        self.adjustSize()
        Toast._open = [x for x in Toast._open if isValid(x)][-3:] + [self]
        y = 122   # below the header and the page's own buttons; the bottom right holds Next and Create
        for x in reversed(Toast._open):
            x.move(window.width() - x.width() - 20, y)
            y += x.height() + 8
        self.show()
        self.raise_()
        if theme.manager.animated:
            fx = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(fx)
            a = self._fade = QPropertyAnimation(fx, b"opacity", self)
            a.setDuration(160), a.setStartValue(0.0), a.setEndValue(1.0)
            a.finished.connect(lambda: self.setGraphicsEffect(None))
            a.start()
        QTimer.singleShot(12000 if kind == "error" else 5000, self, self._gone)

    def _gone(self):
        self.hide()
        self.deleteLater()


def toast(owner: QWidget, text: str, kind: str = "info"):
    w = owner.window()
    text = system.words(logger.scrub(text))
    if hasattr(w, "notify"):
        w.notify(text, kind)
    else:
        Toast(w, text, kind)


# ---- logs, jobs, charts --------------------------------------------------

class LogView(QPlainTextEdit):
    def __init__(self, max_lines: int = 5000):
        super().__init__()
        self.setReadOnly(True)
        self.setProperty("mono", True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setMaximumBlockCount(max_lines)

    def add(self, lines: Sequence[str]):
        if lines:
            bar = self.verticalScrollBar()
            at_end = bar.value() >= bar.maximum() - 4
            self.appendPlainText("\n".join(lines))
            if at_end:
                bar.setValue(bar.maximum())


class JobPanel(QWidget):
    """Live state, progress and log of one job."""
    finished = Signal(object)

    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.job, self._pos = ctx, None, 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.text = label("", "heading", True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.stop = button("Stop", self._stop, "danger", "stop")
        self.log = LogView()
        v.addLayout(row(self.text, None, self.stop, stretch=False))
        v.addWidget(self.bar)
        v.addWidget(self.log, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._tick)
        self.hide()

    def watch(self, job):
        self.job, self._pos = job, 0
        self.log.clear()
        self.show()
        self.timer.start()
        self._tick()

    def _stop(self):
        if self.job and confirm(self, "Stop this job?", f"'{self.job.name}' will be stopped. Work that is already done is not undone.", "Stop job", True):
            self.ctx.jobs.cancel(self.job.id)

    def _tick(self):
        job = self.job
        active = job.active
        new = job.total - self._pos   # total counts every line; job.lines keeps only the latest
        if new > 0:
            self.log.add(list(job.lines)[-new:])
            self._pos += new
        self.text.setText(f"{job.state}: {job.operation}" if active else f"{job.state}{': ' + job.error if job.error else ''}")
        self.bar.setRange(0, 0 if active and job.progress is None else 100)   # moving bar = cannot be measured
        if job.progress is not None:
            self.bar.setValue(int(job.progress))
        elif not active:
            self.bar.setValue(0)
        self.stop.setVisible(active)
        if not active:
            self.timer.stop()
            self.finished.emit(job)


class LineChart(QWidget):
    """Small history chart of one measured value."""
    def __init__(self, title: str, unit: str = "%", top: Optional[float] = 100, points: int = 60):
        super().__init__()
        self.title, self.unit, self.top, self.points, self.values = title, unit, top, points, []
        self.setMinimumHeight(130)

    def push(self, value: Optional[float]):
        if value is not None:
            self.values = (self.values + [float(value)])[-self.points:]
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(8, 28, -8, -8)
        p.setPen(QColor(C["text"]))
        last = f"{self.values[-1]:.1f}{self.unit}" if self.values else "No data yet"
        p.drawText(8, 18, f"{self.title}   {last}")
        p.setPen(QPen(QColor(C["border"]), 1))
        for i in range(3):
            y = r.top() + i * r.height() / 2
            p.drawLine(r.left(), int(y), r.right(), int(y))
        if len(self.values) > 1:
            top = self.top or max(max(self.values) * 1.15, 1)
            p.setPen(QPen(QColor(C["accent"]), 2))
            step = r.width() / (self.points - 1)
            pts = [(r.right() - (len(self.values) - 1 - i) * step, r.bottom() - min(v, top) / top * r.height()) for i, v in enumerate(self.values)]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                p.drawLine(int(x1), int(y1), int(x2), int(y2))


def open_folder(path: str):
    if path and Path(path).is_dir():
        system.current.open_path(path)
    else:
        raise ValueError(f"The folder does not exist: {path or '(none set)'}")


# ---- page base ----------------------------------------------------------

class Page(QWidget):
    title, subtitle = "", ""

    def __init__(self, ctx, window):
        super().__init__()
        self.ctx, self.win = ctx, window
        self.setObjectName("page")
        v = QVBoxLayout(self)
        bind(self, lambda: (v.setContentsMargins(*theme.T["page"]), v.setSpacing(theme.T["gap"])))
        head = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(self.title, "title"))
        self.sub = label(self.subtitle, "muted", True)
        text.addWidget(self.sub)
        head.addLayout(text, 1)
        self.actions_box = QWidget()
        self.actions = QHBoxLayout(self.actions_box)
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        head.addWidget(self.actions_box)
        v.addLayout(head)
        self.content = QWidget()
        v.addWidget(self.content, 1)
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(14)
        self.build()
        dress(self, lazy=True)

    def showEvent(self, e):
        dress(self, lazy=True)
        super().showEvent(e)

    def build(self):
        pass

    def on_show(self, **kw):
        """Called each time the page is opened."""

    def refresh(self):
        pass

    def action(self, text, fn, kind="", icon_name="", tip=""):
        b = button(text, fn, kind, icon_name, tip)
        self.actions.addWidget(b)
        return b

    def add(self, item, stretch: int = 0):
        self.body.addWidget(item, stretch) if isinstance(item, QWidget) else self.body.addLayout(item, stretch)
        return item

    def run(self, fn, ok=None, fail=None):
        run_async(self, fn, ok, fail)

    def guard(self, fn, *a):
        """Run a quick UI action and show its error instead of crashing."""
        try:
            return fn(*a)
        except Exception as e:
            show_error(self, str(e))

    def need(self, table: DataTable, what: str) -> Optional[dict]:
        r = table.current()
        if not r:
            toast(self, f"Select {what} in the list first.", "warning")
        return r

    def allow_change(self, action: str, name: str = "") -> bool:
        """Extra confirmation before changing a production database."""
        prof = self.ctx.profile(name)
        production = prof.get("environment") == "Production"
        if prof.get("read_only", production):
            show_error(self, f"'{prof['name']}' is in read-only mode, so nothing was changed. Turn that off in Connections first.",
                       "This connection is protected")
            return False
        if not production:
            return True
        return confirm_typed(self, "This is a PRODUCTION database", f"{action} on '{prof['name']}'.", prof["name"], "Continue")
