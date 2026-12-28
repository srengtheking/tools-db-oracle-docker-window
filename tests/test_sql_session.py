"""A SQL tab never loses, saves or moves uncommitted work without an explicit answer."""

import helpers  # first: isolates settings and credentials
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core.context import AppContext
from app.services import oracle_service as ora
from app.ui.main_window import MainWindow
from helpers import FakeDocker

SQL = "app.ui.pages.sql_page."


class FakeWorkspace:
    made = []

    def __init__(self, profile, read_only):
        self.profile, self.read_only, self.calls, self.in_transaction, self.fail_commit = profile, read_only, [], False, False
        self.gate = None
        FakeWorkspace.made.append(self)

    def execute(self, sql, limit=0):
        self.calls.append(sql)
        if self.gate:
            self.gate.wait(10)
        kind = ora.classify(sql)
        self.in_transaction = self.in_transaction or kind == "dml"
        return {"kind": kind, "columns": [], "rows": [], "more": False, "count": 1, "output": "", "warning": "", "seconds": 0.0}

    def commit(self):
        self.calls.append("commit")
        if self.fail_commit:
            raise ora.OracleError("ORA-02091")
        self.in_transaction = False

    def rollback(self):
        self.calls.append("rollback")
        self.in_transaction = False

    def cancel(self):
        self.calls.append("cancel")

    def close(self):
        self.calls.append("close")


class TestSession(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.ctx = AppContext(legacy_config=Path("no-such-file"))
        cls.ctx.docker = FakeDocker()
        for n in ("A", "B"):
            cls.ctx.register_profile(n, {"container": "", "host": n.lower(), "service": "X", "username": "u", "password": "", "port": 1, "environment": "Local"})
        cls.ctx.config.set_active_profile_name("A")
        cls.win = MainWindow(cls.ctx)
        cls.win.go("sql")
        cls.page = cls.win.pages["sql"]

    @classmethod
    def tearDownClass(cls):
        with mock.patch("app.ui.main_window.confirm", return_value=True):
            cls.win.close()
        cls.ctx.store.close()

    def setUp(self):
        FakeWorkspace.made = []
        p = mock.patch.object(ora, "Workspace", FakeWorkspace)
        p.start()
        self.addCleanup(p.stop)
        self.tab = self.page.new_tab()
        self.tab.profile.setCurrentText("A")

    def spin(self, until, seconds=5):
        end = time.time() + seconds
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(0.003)
        self.assertTrue(until())

    def change(self, sql="insert into t values (1)"):
        self.tab._execute([sql])
        self.spin(lambda: not self.tab.busy)
        return self.tab.ws

    def switch(self, answer):
        with mock.patch(SQL + "choose", return_value=answer) as c:
            self.tab.profile.setCurrentText("B")
            self.spin(lambda: not self.tab.busy)
        return c

    def test_cancel_keeps_connection_and_session(self):
        ws = self.change()
        self.switch(None).assert_called_once()
        self.assertEqual((self.tab.profile.currentText(), self.tab.ws, ws.in_transaction), ("A", ws, True))
        self.assertEqual(ws.calls, ["insert into t values (1)"])

    def test_commit_then_switch(self):
        ws = self.change()
        self.switch("commit")
        self.assertEqual(ws.calls[1:], ["commit", "close"])
        self.assertEqual((self.tab.ws, self.tab.profile.currentText()), (None, "B"))
        self.assertEqual(self.change("select 1 from dual").profile["host"], "b")

    def test_rollback_never_commits(self):
        ws = self.change()
        self.switch("rollback")
        self.assertEqual(ws.calls[1:], ["close"])

    def test_failed_commit_keeps_everything(self):
        ws = self.change()
        ws.fail_commit = True
        with mock.patch(SQL + "show_error") as e:
            self.switch("commit")
        e.assert_called_once()
        self.assertEqual((self.tab.ws, self.tab.profile.currentText()), (ws, "A"))
        self.assertNotIn("close", ws.calls)

    def test_no_question_without_changes(self):
        ws = self.change("select 1 from dual")
        self.switch(None).assert_not_called()
        self.assertEqual((ws.calls[-1], self.tab.ws), ("close", None))

    def test_running_statement_is_not_closed(self):
        ws = self.change("select 1 from dual")
        ws.gate = threading.Event()
        self.tab._execute(["select 2 from dual"])
        self.assertFalse(self.tab.profile.isEnabled())
        with mock.patch(SQL + "show_error"):
            self.tab._switched("B")
        self.assertIs(self.tab.ws, ws)
        self.assertNotIn("close", ws.calls)
        ws.gate.set()
        self.spin(lambda: not self.tab.busy)

    def test_edited_connection_does_not_move_the_session(self):
        ws, p = self.change(), self.ctx.config.get_profile("A")
        p["host"] = "elsewhere"
        try:
            with mock.patch(SQL + "choose", return_value=None) as c:
                self.tab._execute(["insert into t values (2)"])
            c.assert_called_once()
            self.assertEqual((self.tab.ws, len(ws.calls)), (ws, 1))       # nothing ran anywhere
            with mock.patch(SQL + "choose", return_value="commit"):
                self.tab._execute(["insert into t values (3)"])
                self.spin(lambda: not self.tab.busy and self.tab.ws is not ws)
            self.assertEqual(ws.calls[1:], ["commit", "close"])
            self.assertEqual(self.tab.ws.profile["host"], "elsewhere")
        finally:
            p["host"] = "a"

    def test_protection_cannot_be_switched_off_under_a_session(self):
        p = self.ctx.config.get_profile("A")
        p["read_only"] = True
        try:
            ws = self.change("select 1 from dual")
            self.assertTrue(ws.read_only)
            p["read_only"] = False
            self.assertTrue(self.tab.read_only())        # until a new session is opened
            new = self.change("select 2 from dual")
            self.assertIsNot(new, ws)
            p["read_only"] = True
            self.assertTrue(self.tab.read_only())        # protection works at once
        finally:
            p["read_only"] = False

    def test_tabs_are_independent(self):
        first = self.change()
        self.tab = self.page.new_tab()
        second = self.change("select 1 from dual")
        self.assertIsNot(first, second)
        self.assertTrue(first.in_transaction and not second.in_transaction)

    def test_ddl_warns_about_the_implicit_commit(self):
        with mock.patch(SQL + "confirm", return_value=False) as c:
            self.tab._execute(["insert into t values (1)", "create table x (a number)"])
        self.assertIn("commits", c.call_args[0][1])
        self.assertEqual(FakeWorkspace.made, [])

    def test_opening_the_page_again_changes_nothing(self):
        ws = self.change()
        self.ctx.config.set_active_profile_name("B")
        try:
            self.page.on_show()
            self.assertEqual((self.tab.ws, self.tab.profile.currentText()), (ws, "A"))
        finally:
            self.ctx.config.set_active_profile_name("A")

    def test_passwords_are_not_in_messages_or_history(self):
        with mock.patch(SQL + "confirm", return_value=True):
            self.change('create user z identified by "Secret_77x"')
        self.assertNotIn("Secret_77x", self.tab.messages.toPlainText() + str(self.ctx.store.sql_history()))


class TestWorkspace(unittest.TestCase):
    def test_close_waits_for_the_running_statement(self):
        gate, order, con = threading.Event(), [], mock.MagicMock()
        cur = con.cursor.return_value
        cur.description, cur.rowcount, cur.warning = None, 0, None
        cur.execute.side_effect = lambda *_: (gate.wait(5), order.append("done"))
        con.cancel.side_effect = lambda: (order.append("cancel"), gate.set())
        con.close.side_effect = lambda: order.append("close")
        with mock.patch.object(ora, "connect", return_value=con):
            ws = ora.Workspace({}, False)
        th = threading.Thread(target=lambda: ws.execute("update t set a=1 where b=1"))
        th.start()
        while not ws.running:
            time.sleep(0.002)
        ws.close()
        th.join()
        self.assertEqual(order, ["cancel", "done", "close"])
        con.commit.assert_not_called()
        ws.cancel()
        self.assertEqual(con.cancel.call_count, 1)     # nothing runs: nothing to cancel


if __name__ == "__main__":
    unittest.main()
