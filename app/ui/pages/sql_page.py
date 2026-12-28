"""SQL workspace: tabs with their own session, explicit commit and rollback."""

import re
import time
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QShortcut, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QFileDialog, QPlainTextEdit, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget

from app.services import export
from app.services import oracle_service as ora
from app.ui.i18n import t
from app.ui.theme import C, bind, tint
from app.ui.widgets import DataTable, Dialog, LogView, Page, button, choose, combo, confirm, label, row, run_async, show_error, toast

KEYWORDS = ("select from where and or not in is null like between exists insert into values update set delete merge using when matched then create alter drop truncate table view index "
            "sequence procedure function package body trigger type replace as on group by order having union all distinct join left right inner outer full cross with connect start prior level "
            "begin end declare exception if elsif else loop while for return cursor open fetch close commit rollback savepoint grant revoke to primary key foreign references constraint unique "
            "check default case raise others execute immediate bulk collect limit offset fetch next rows only first asc desc user identified tablespace").split()


class Highlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.colours()

    def colours(self):
        def fmt(color, bold=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.DemiBold)
            return f
        self.rules = [(re.compile(r"\b(" + "|".join(KEYWORDS) + r")\b", re.I), fmt(C["accent"], True)),
                      (re.compile(r"\b(varchar2|nvarchar2|number|date|timestamp|clob|nclob|blob|char|integer|raw|sysdate|systimestamp|nvl|count|sum|min|max|avg|to_char|to_date|dbms_\w+)\b", re.I), fmt(C["warning"])),
                      (re.compile(r"\b\d+(\.\d+)?\b"), fmt(C["warning"]))]
        self.string, self.comment = fmt(C["ok"]), fmt(C["muted"])

    def highlightBlock(self, text):
        for rx, f in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)
        i, n = 0, len(text)
        state = self.previousBlockState()   # 1 = inside /* */, 2 = inside a string
        self.setCurrentBlockState(0)
        while i < n or state in (1, 2):
            if state == 1 or text.startswith("/*", i):
                j = text.find("*/", i if state == 1 else i + 2)
                end = n if j < 0 else j + 2
                self.setFormat(i, end - i, self.comment)
                if j < 0:
                    return self.setCurrentBlockState(1)
            elif state == 2 or text[i] == "'":
                j = text.find("'", i if state == 2 else i + 1)
                end = n if j < 0 else j + 1
                self.setFormat(i, end - i, self.string)
                if j < 0:
                    return self.setCurrentBlockState(2)
            elif text.startswith("--", i):
                return self.setFormat(i, n - i, self.comment)
            else:
                end = i + 1
            state, i = 0, end


class _Gutter(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, e):
        ed, p = self.editor, QPainter(self)
        p.fillRect(e.rect(), QColor(C["card"]))
        p.setPen(QColor(C["muted"]))
        p.setFont(ed.font())
        b = ed.firstVisibleBlock()
        top = ed.blockBoundingGeometry(b).translated(ed.contentOffset()).top()
        while b.isValid() and top <= e.rect().bottom():
            h = ed.blockBoundingRect(b).height()
            p.drawText(0, int(top), self.width() - 6, int(h), Qt.AlignRight | Qt.AlignTop, str(b.blockNumber() + 1))
            top += h
            b = b.next()


class Editor(QPlainTextEdit):
    def __init__(self, text=""):
        super().__init__(text)
        self.setProperty("mono", True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setPlaceholderText("Write SQL here.  Ctrl+Enter runs the current statement or the selection, F5 runs the whole script.")
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.gutter = _Gutter(self)
        self.high = Highlighter(self.document())
        bind(self, self._look)
        self.blockCountChanged.connect(lambda _: self.setViewportMargins(self.gutter_width(), 0, 0, 0))
        self.updateRequest.connect(lambda r, dy: self.gutter.scroll(0, dy) if dy else self.gutter.update())
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _look(self):
        """Only the colours change: text, cursor, selection and undo history stay."""
        self.high.colours()
        self.high.rehighlight()
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        self.gutter.update()

    def gutter_width(self):
        return 16 + self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        r = self.contentsRect()
        self.gutter.setGeometry(QRect(r.left(), r.top(), self.gutter_width(), r.height()))


def format_sql(text: str) -> str:
    """Light formatting: upper-case keywords and one clause per line. Strings and comments stay as they are."""
    parts = re.split(r"('(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/)", text, flags=re.S)
    for i in range(0, len(parts), 2):
        p = re.sub(r"\b(" + "|".join(KEYWORDS) + r")\b", lambda m: m.group(1).upper(), parts[i], flags=re.I)
        if not re.search(r"\b(BEGIN|DECLARE)\b", text, re.I):
            p = re.sub(r"[ \t]*\n?[ \t]*\b(FROM|WHERE|GROUP BY|ORDER BY|HAVING|UNION ALL|UNION|(?:LEFT |RIGHT |INNER |FULL |CROSS )(?:OUTER )?JOIN|(?<!LEFT )(?<!RIGHT )(?<!INNER )(?<!OUTER )(?<!FULL )(?<!CROSS )JOIN)\b", r"\n\1", p)
            p = re.sub(r"[ \t]+\b(AND|OR)\b(?=\s)", r"\n  \1", p) if "BETWEEN" not in p else p
        parts[i] = p
    return "".join(parts)


class SqlTab(QWidget):
    def __init__(self, page, text="", path=""):
        super().__init__()
        self.page, self.ctx, self.path = page, page.ctx, path
        self.ws, self.ws_name, self.ws_prof, self.busy, self.grid, self.result, self.dead = None, "", {}, False, None, None, False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        self.profile = combo(list(self.ctx.config.get_all_profiles()))
        self.profile.setCurrentText(self.ctx.active_name)
        self.profile.currentTextChanged.connect(self._switched)
        self.limit = QSpinBox()
        self.limit.setRange(10, 50000), self.limit.setValue(1000), self.limit.setPrefix("Max rows ")
        self.run_b, self.cancel_b = button("Run", self.run_current, "primary", "play", "Ctrl+Enter"), button("Cancel", self._cancel, icon_name="stop")
        self.commit_b, self.roll_b = button("Commit", lambda: self._end("commit")), button("Rollback", lambda: self._end("rollback"))
        self.mode = label("", "muted")
        self.mode.setToolTip("Read-only mode is a check in this application that prevents mistakes. For real protection, connect with a database account "
                             "that has only SELECT privileges.")
        v.addLayout(row(self.profile, self.run_b, button("Run script", self.run_script, tip="F5"), self.cancel_b, self.commit_b, self.roll_b, self.limit, None, self.mode, stretch=False))
        split = QSplitter(Qt.Vertical)
        self.editor = Editor(text)
        split.addWidget(self.editor)
        self.out = QTabWidget()
        self.messages = LogView()
        self.grid_box = QWidget()
        self.gv = QVBoxLayout(self.grid_box)
        self.gv.setContentsMargins(0, 4, 0, 0)
        self.info = label("", "muted")
        self.info.setText("Results appear here.")
        self.exports = [button("Export CSV", lambda: self._export("csv")), button("Export Excel", lambda: self._export("xlsx"))]
        self.gv.addLayout(row(self.info, None, *self.exports, stretch=False))
        for b in self.exports:
            b.hide()
        self.out.addTab(self.grid_box, "Result"), self.out.addTab(self.messages, "Messages")
        split.addWidget(self.out)
        split.setSizes([320, 320])
        v.addWidget(split, 1)
        self._state()

    def _saved(self):
        """The connection as it is saved now, or {} when it was deleted."""
        try:
            return self.ctx.profile(self.profile.currentText())
        except ValueError:
            return {}

    def read_only(self):
        """An open session keeps the protection it started with. Turning protection on works at once."""
        return ora.is_read_only(self._saved()) or bool(self.ws and self.ws.read_only)

    def outdated(self):
        """The saved connection now points to another database or account, or protection was turned off, since this session opened."""
        p = self._saved()
        return bool(self.ws) and bool(p) and (ora.identity(p) != ora.identity(self.ws_prof) or ora.is_read_only(p) != self.ws.read_only)

    def _state(self):
        self.run_b.setEnabled(not self.busy), self.cancel_b.setEnabled(self.busy), self.profile.setEnabled(not self.busy)
        open_ = bool(self.ws) and not self.busy and self.ws.in_transaction and not self.ws.read_only
        self.commit_b.setEnabled(open_), self.roll_b.setEnabled(open_)
        self.mode.setText(t("Uncommitted changes" if open_ else "Read-only" if self.read_only() else "Auto-commit is off"))
        tint(self.mode, "warning" if open_ else "")

    def _switched(self, _):
        """Another connection was chosen for this tab."""
        self.leave_session(f"This tab has uncommitted changes on '{self.ws_name}'.", self._state, self._stay)

    def _stay(self):
        self.profile.blockSignals(True)
        if self.profile.findText(self.ws_name) < 0:
            self.profile.addItem(self.ws_name)
        self.profile.setCurrentText(self.ws_name)
        self.profile.blockSignals(False)
        self._state()

    def leave_session(self, why, then, stay):
        """Close the session. With open changes the user decides first. then() runs after it is closed, stay() when it was kept."""
        ws = self.ws
        if ws is None:
            return then()
        if self.busy:
            show_error(self, "A statement is still running. Wait for it, or press Cancel first.")
            return stay()
        what = "rollback"
        if ws.in_transaction and not ws.read_only:
            what = choose(self, "Uncommitted changes", f"{why}\n\nCommit saves them permanently. Rollback discards them.",
                          [("commit", "Commit", "primary"), ("rollback", "Rollback", "danger")])
            if what is None:
                return stay()
        self.busy = True
        self._state()

        def work():
            if what == "commit":
                ws.commit()     # raises when it fails: the session then stays open
            ws.close()

        def done(_):
            self.busy, self.ws = False, None
            then()

        def failed(e):
            self.busy = False
            stay()
            show_error(self, f"The changes could not be committed, so the session stays open.\n\n{e}")
        run_async(self, work, done, failed)

    def close_session(self):
        """For a tab or window that is closing: a running statement is stopped, then open changes are rolled back."""
        ws, self.ws, self.dead = self.ws, None, True
        if ws:
            run_async(self.page, ws.close)

    def pending(self):
        ws = self.ws
        return bool(ws) and not ws.read_only and (self.busy or ws.in_transaction)

    def run_current(self):
        cur = self.editor.textCursor()
        if cur.hasSelection():
            text = cur.selectedText().replace("\u2029", "\n")
            stmts = [s for _, _, s in ora.split_statements(text)]
        else:
            pos, all_ = cur.position(), ora.split_statements(self.editor.toPlainText())
            hit = next((x for x in all_ if x[0] <= pos <= x[1]), None) or next((x for x in reversed(all_) if x[1] <= pos), None) or (all_[0] if all_ else None)
            stmts = [hit[2]] if hit else []
        self._execute(stmts)

    def run_script(self):
        self._execute([s for _, _, s in ora.split_statements(self.editor.toPlainText())])

    def _execute(self, stmts):
        if self.busy or not stmts:
            return
        if self.outdated():
            return self.leave_session(f"The connection '{self.ws_name}' was edited, but this tab still works on "
                                      f"{self.ws_prof.get('username')}@{self.ws_prof.get('host')}/{self.ws_prof.get('service')} and has uncommitted changes there.",
                                      lambda: self._execute(stmts), self._state)
        name, ro = self.profile.currentText(), self.read_only()
        prof = self._saved() or (self.ws_prof if self.ws else None)
        if not prof:
            return show_error(self, f"The connection '{name}' does not exist any more.")
        if not ro:
            risks = [(s, ora.danger(s)) for s in stmts if ora.danger(s)]
            if risks and not confirm(self, "Run this statement?", "\n\n".join(f"{s[:200]}\n→ {why}" for s, why in risks[:5]) + (f"\n\nConnection: {name} ({prof.get('environment', 'Local')})"), "Run", True):
                return
            kinds = [ora.classify(s) for s in stmts]
            open_ = bool(self.ws) and self.ws.in_transaction or "ddl" in kinds and any(k in ("dml", "plsql") for k in kinds[:kinds.index("ddl")])
            if "ddl" in kinds and open_ and not confirm(
                    self, "This commits your changes", "Oracle commits open changes automatically before CREATE, ALTER, DROP and similar statements.", "Run and commit", True):
                return
        self.busy = True
        self._state()
        limit = self.limit.value()
        self.stop = False

        def work():
            if self.ws is None:
                ws = ora.Workspace(prof, ro)
                if self.dead:      # the tab was closed while it connected
                    ws.close()
                    return []
                self.ws, self.ws_name, self.ws_prof = ws, name, prof
            ws, results = self.ws, []
            for s in stmts:
                if self.stop:
                    results.append((s, None, "Stopped before this statement."))
                    break
                try:
                    r = ws.execute(s, limit)
                    results.append((s, r, ""))
                    self.ctx.store.add_sql(time.time(), name, ora.safe_sql(s), True, f"{r['seconds']:.2f} s")
                except ora.OracleError as e:
                    results.append((s, None, str(e)))
                    self.ctx.store.add_sql(time.time(), name, ora.safe_sql(s), False, str(e)[:300])
                    break
            return results
        run_async(self, work, self._show, self._failed)

    def _failed(self, e):
        self.busy = False       # only connecting raises here; an open session is kept
        self.messages.add([f"ERROR: {e}"])
        self.out.setCurrentIndex(1)
        self._state()

    def _show(self, results):
        self.busy, shown = False, None
        first = self.ctx.settings["onboarding"] or {}
        if not first.get("query") and any(r and r["kind"] == "query" for _, r, err in results if not err):
            self.ctx.settings.set("onboarding", {**first, "query": True})     # for the checklist of Getting Started
        for s, r, err in results:
            head = " ".join(ora.safe_sql(s).split())[:90]
            if err:
                self.messages.add([f"✗ {ora.logger.scrub(head)}", f"  {err}"])
                if re.search(r"DPY-(1001|4011)|ORA-(03113|03114|01012|00028)", err):
                    self.close_lost()
            else:
                text = f"{r['count']} row(s)" + (" shown, more exist" if r["more"] else "") if r["kind"] == "query" else f"{max(r['count'], 0)} row(s) changed, not committed" if r["kind"] == "dml" else "Done"
                self.messages.add([f"✓ {ora.logger.scrub(head)}", f"  {text} · {r['seconds']:.3f} s"] + ([r["output"]] if r["output"] else []) + ([f"  Warning: {r['warning']}"] if r["warning"] else []))
                if r["columns"]:
                    shown = r
        if shown:
            if self.grid:
                self.grid.deleteLater()
            self.result = shown
            self.grid = DataTable([(c, i) for i, c in enumerate(shown["columns"])], empty="The query returned no rows.")
            self.grid.set_rows([dict(enumerate(x)) for x in shown["rows"]])
            self.gv.insertWidget(0, self.grid, 1)
            for b in self.exports:
                b.show()
            self.info.setText(f"{shown['count']} rows{' (more exist: raise Max rows)' if shown['more'] else ''} · {shown['seconds']:.3f} s")
        self.out.setCurrentIndex(0 if shown and results and not results[-1][2] else 1)
        self._state()

    def close_lost(self):
        """The database ended this session. The next statement connects again."""
        ws, self.ws = self.ws, None
        self.messages.add(["  The session has ended. Changes that were not committed are rolled back by the database."])
        if ws:
            run_async(self.page, ws.close)

    def _cancel(self):
        self.stop = True
        if self.ws:
            run_async(self, self.ws.cancel)

    def _end(self, what):
        self.busy = True
        self._state()

        def done(_):
            self.busy = False
            self.messages.add([f"✓ {what.title()}"])
            self._state()
        run_async(self, getattr(self.ws, what), done, lambda e: (setattr(self, "busy", False), self._state(), show_error(self, str(e))))

    def _export(self, kind):
        if not self.result:
            return toast(self, "Run a query first.", "warning")
        p = QFileDialog.getSaveFileName(self, "Export result", f"result.{kind}", f"{kind.upper()} (*.{kind})")[0]
        if p:
            fn, r = (export.to_xlsx if kind == "xlsx" else export.to_csv), self.result
            run_async(self, lambda: fn(p, r["columns"], r["rows"]), lambda _: toast(self, f"{r['count']} rows saved to {p}", "success"))


class SqlPage(Page):
    title, subtitle = "SQL Workspace", "Changes are saved only when you press Commit"

    def build(self):
        self.action("Open…", self._open, icon_name="folder")
        self.action("Save", self._save, icon_name="file")
        self.action("Format", self._format)
        self.action("History", self._history, icon_name="history")
        self.action("New tab", lambda: self.new_tab(), "primary", "add")
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close)
        self.add(self.tabs, 1)
        for key, fn in (("Ctrl+Return", lambda: self.tab().run_current()), ("F5", lambda: self.tab().run_script()), ("Ctrl+S", self._save), ("Ctrl+O", self._open), ("Ctrl+T", lambda: self.new_tab())):
            QShortcut(QKeySequence(key), self, activated=fn, context=Qt.WidgetWithChildrenShortcut)
        self.new_tab()

    def on_show(self, text="", **kw):
        if text:
            if self.tab().editor.toPlainText().strip():
                self.new_tab(text)
            else:
                self.tab().editor.setPlainText(text)
        names = list(self.ctx.config.get_all_profiles())
        for i in range(self.tabs.count()):
            x = self.tabs.widget(i)
            if x.busy:
                continue
            keep = x.ws_name if x.ws else self.ctx.active_name if x is self.tab() else x.profile.currentText()
            x.profile.blockSignals(True)
            x.profile.clear(), x.profile.addItems(names)
            if x.ws and keep not in names:
                x.profile.addItem(keep)      # deleted meanwhile: the open session stays usable
            x.profile.setCurrentText(keep)
            x.profile.blockSignals(False)
            x._state()
        self.tab().editor.setFocus()

    def tab(self) -> SqlTab:
        return self.tabs.currentWidget()

    def new_tab(self, text="", path=""):
        t = SqlTab(self, text, path)
        self.tabs.setCurrentIndex(self.tabs.addTab(t, Path(path).name if path else f"SQL {self.tabs.count() + 1}"))
        return t

    def pending(self):
        return any(self.tabs.widget(i).pending() for i in range(self.tabs.count()))

    def _close(self, i):
        t = self.tabs.widget(i)
        if t.busy and not confirm(self, "A statement is still running", "Closing this tab stops the statement and rolls back changes that are not committed.", "Stop and close", True):
            return
        if not t.busy and t.pending() and not confirm(self, "Discard uncommitted changes?", "Closing this tab rolls back changes that are not committed.", "Discard", True):
            return
        t.close_session()
        self.tabs.removeTab(i)
        t.deleteLater()
        if not self.tabs.count():
            self.new_tab()

    def _open(self):
        p = QFileDialog.getOpenFileName(self, "Open SQL file", "", "SQL (*.sql *.txt);;All files (*)")[0]
        if p:
            def go():
                if Path(p).stat().st_size > 20 * 1024 ** 2:
                    raise ValueError("This file is larger than 20 MB. Run it with SQL*Plus instead.")
                raw = Path(p).read_bytes()
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = raw.decode("cp1252", "replace")
                    toast(self, "This file is not UTF-8. It was read as Windows-1252: check special characters before running it.", "warning")
                self.new_tab(text.replace("\r\n", "\n"), p)
            self.guard(go)

    def _save(self):
        t = self.tab()
        p = t.path or QFileDialog.getSaveFileName(self, "Save SQL file", "script.sql", "SQL (*.sql)")[0]
        if p:
            self.guard(Path(p).write_text, t.editor.toPlainText(), "utf-8")
            t.path = p
            self.tabs.setTabText(self.tabs.currentIndex(), Path(p).name)
            toast(self, f"Saved {p}", "success")

    def _format(self):
        cur = self.tab().editor.textCursor()
        if not cur.hasSelection():
            cur.select(QTextCursor.Document)
        cur.insertText(format_sql(cur.selectedText().replace("\u2029", "\n")))

    def _history(self):
        from app.ui.pages.dashboard import when
        table = DataTable([("Time", "at", when), ("Connection", "profile"), ("Result", "ok", lambda v: "ok" if v else "error"), ("SQL", "sql"), ("Info", "info")], empty="No statements yet.")
        table.set_rows(self.ctx.store.sql_history())
        d = Dialog(self, "SQL history", "Open in a new tab", check=lambda: None if table.current() else "Select a statement.", width=900)
        table.setMinimumHeight(380)
        table.activated.connect(lambda _: d.accept())
        d.body.addWidget(table)
        if d.exec():
            self.new_tab(table.current()["sql"])
