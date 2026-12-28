"""A login that the database refused is never repeated by the program itself. Every test counts the real connection attempts."""

import helpers  # first: isolates settings and credentials
import threading
import time
import unittest
from unittest import mock

import oracledb
from PySide6.QtWidgets import QApplication

from app.core.context import AppContext
from app.services import diagnostics, provision
from app.services import oracle_service as ora
from app.ui.main_window import MainWindow
from app.ui.pages import start_page

REFUSED = {"ORA-01017": "invalid username/password; logon denied", "ORA-28000": "The account is locked.", "ORA-28001": "the password has expired"}
A = {"host": "db1", "port": 1521, "service": "ORCL", "username": "scott", "password": "wrong-One1", "container": "", "environment": "Testing"}


class Login(unittest.TestCase):
    code = "ORA-01017"

    def setUp(self):
        for x in (ora._refused, ora._accepted, ora._logins):
            x.clear()
        self.addCleanup(ora._refused.clear)
        p = mock.patch.object(ora.oracledb, "connect", side_effect=lambda **kw: self.answer(**kw))
        self.connect = p.start()
        self.addCleanup(p.stop)
        self.good = ""

    def answer(self, **kw):
        if self.good and kw["password"] == self.good:
            return mock.MagicMock()
        raise oracledb.DatabaseError(f"{self.code}: {REFUSED[self.code]}")

    def tries(self):
        return self.connect.call_count

    def fails(self, fn, *a):
        with self.assertRaises(ora.OracleError) as e:
            fn(*a)
        self.assertNotIn(A["password"], str(e.exception))
        return str(e.exception)


class TestRules(Login):
    def test_each_refusal_is_final_for_automatic_checks(self):
        for self.code in REFUSED:
            with self.subTest(self.code):
                self.setUp()
                first = self.fails(ora.check, A)
                self.assertIn(self.code, first)
                for _ in range(4):
                    self.assertIn("Not tried again", self.fails(ora.check, A))
                self.assertEqual(self.tries(), 1)
                self.assertTrue(ora.was_refused(A))
                self.fails(ora.test, A)             # the button: exactly one more
                self.assertEqual(self.tries(), 2)
                self.fails(ora.check, A)            # and protected again after it
                self.assertEqual(self.tries(), 2)

    def test_changed_login_is_a_new_one(self):
        self.fails(ora.check, A)
        self.good = "Right-One1"
        for change in ({"password": "other-One1"}, {"username": "hr"}, {"service": "ORCL2"}, {"host": "db2"}, {"role": "SYSDBA"}):
            self.assertFalse(ora.was_refused({**A, **change}))
        with mock.patch.object(ora, "database_info", return_value={"version": "19"}):
            self.assertEqual(ora.check({**A, "password": self.good})["version"], "19")
        self.assertEqual(self.tries(), 2)
        self.fails(ora.check, A)                    # the old password stays refused
        self.assertEqual(self.tries(), 2)

    def test_upper_and_lower_case_user_is_one_login(self):
        self.fails(ora.check, A)
        self.fails(ora.check, {**A, "username": "SCOTT"})
        self.assertEqual(self.tries(), 1)

    def test_pages_that_open_together_send_one_password(self):
        def slow(**kw):
            time.sleep(0.05)
            raise oracledb.DatabaseError("ORA-01017: invalid username/password")
        self.connect.side_effect = slow
        threads = [threading.Thread(target=lambda: self.fails(ora.check, A)) for _ in range(8)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(self.tries(), 1)

    def test_a_working_login_does_not_wait_and_can_become_refused(self):
        self.good = A["password"]
        ora.connect(A)
        with ora._logins[ora._login_key(A)]:        # somebody else is still logging in
            t = threading.Thread(target=ora.connect, args=(A,))
            t.start(), t.join(5)
            self.assertFalse(t.is_alive())
        self.good = ""                              # changed by somebody on the server
        self.fails(ora.connect, A), self.fails(ora.connect, A)
        self.assertEqual(self.tries(), 3)

    def test_nothing_readable_is_kept(self):
        self.fails(ora.check, A)
        self.assertNotIn(A["password"], repr((ora._refused, ora._accepted, ora._logins)))

    def test_new_database_does_not_repeat_a_refused_login(self):
        for self.code in REFUSED:
            with self.subTest(self.code):
                self.setUp()
                with self.assertRaises(provision.JobFailed):
                    provision._wait_login(mock.MagicMock(), A)
                self.assertEqual(self.tries(), 1)

    def test_diagnostics_do_not_repeat_it(self):
        for _ in range(3):
            rows = diagnostics.run_checks(helpers.FakeDocker(), A)
            self.assertEqual([r["status"] for r in rows if r["check"] == "Oracle login"], ["fail"])
        self.assertEqual(self.tries(), 1)


class TestPages(Login):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.ctx = AppContext()
        cls.ctx.docker = helpers.FakeDocker()
        cls.win = MainWindow(cls.ctx)

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def setUp(self):
        super().setUp()
        self.profile = dict(A, name="One")
        p = mock.patch.object(self.ctx, "profile", side_effect=lambda *a: dict(self.profile))
        p.start(), self.addCleanup(p.stop)

    def settle(self, seconds=0.3):
        """Let the background work of the pages finish."""
        end = time.time() + seconds
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def test_opening_and_refreshing_the_first_page(self):
        for _ in range(3):
            ok, why = start_page.measure(self.ctx)["login"]
            self.assertFalse(ok)
            self.assertIn("ORA-01017", why)
        self.assertEqual(self.tries(), 1)
        for _ in range(3):                          # opened again, and "Check again"
            self.win.go("start"), self.settle()
            self.win.pages["start"].refresh(), self.settle()
            self.win.go("about")
        self.assertEqual(self.tries(), 1)

    def test_switching_connections_and_back(self):
        start_page.measure(self.ctx)
        self.profile = dict(A, name="Two", host="db2")
        start_page.measure(self.ctx)
        self.profile = dict(A, name="One")
        start_page.measure(self.ctx)
        self.assertEqual(self.tries(), 2)           # one for each database

    def test_corrected_password_is_tried(self):
        start_page.measure(self.ctx)
        self.good = "Right-One1"
        self.profile["password"] = self.good
        with mock.patch.object(ora, "database_info", return_value={"version": "12.2", "open_mode": "READ WRITE"}):
            self.assertTrue(start_page.measure(self.ctx)["login"][0])
        self.assertEqual(self.tries(), 2)

    def test_button_tells_and_tries_once(self):
        self.win.go("connections")
        page, said = self.win.pages["connections"], []
        self.settle()
        self.connect.reset_mock()
        with mock.patch.object(page, "_data", return_value=dict(A, host="only-here")), mock.patch.object(page, "run", side_effect=lambda work, ok, fail: self.fails(work)), \
                mock.patch.object(page.result, "setText", side_effect=said.append):
            page._test()
            self.assertEqual((self.tries(), said), (1, ["Connecting…"]))
            page._test()
            self.assertEqual(self.tries(), 2)
            self.assertIn("refused this login before", said[-1])
            page._login(ora.check)                  # "Use this connection"
            self.assertEqual(self.tries(), 2)


if __name__ == "__main__":
    unittest.main()
