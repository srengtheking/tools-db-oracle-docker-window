"""The interface starts, opens every page and protects dangerous actions. Runs without a visible window."""

import helpers  # first: isolates settings and credentials
import time
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core.context import AppContext
from app.core.jobs import JobFailed
from app.ui import i18n
from app.ui.main_window import NAV, PAGES, MainWindow
from helpers import FakeDocker


class TestInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.ctx = AppContext(legacy_config=__import__("pathlib").Path("no-such-file"))
        cls.ctx.docker = FakeDocker()
        cls.ctx.register_profile("Test", {"container": "none", "service": "ORCL", "username": "system", "password": "", "port": 1, "environment": "Local"})
        cls.ctx.config.set_active_profile_name("Test")
        cls.win = MainWindow(cls.ctx)
        cls.win.show()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()
        cls.ctx.store.close()

    def spin(self, seconds=0.2, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(0.005)

    def test_every_page_opens(self):
        for key in PAGES:
            with self.subTest(key):
                self.win.go(key)
                self.spin(0.02)
                self.assertIs(self.win.stack.currentWidget(), self.win.pages[key])

    def test_navigation_is_complete(self):
        self.assertEqual({i[2] for _, items in NAV for i in items}, set(PAGES))

    def test_themes_and_khmer(self):
        try:
            for mode, lang in (("light", "km"), ("dark", "en")):
                self.win.set_look(color_mode=mode)
                self.win.set_language(lang)
                self.win.go("backup")
                self.spin(0.05)
            self.assertEqual(i18n.t("Dashboard"), "Dashboard")
        finally:
            self.win.set_language("en")

    def test_menu_never_folds(self):
        for key in ("containers", "users", "dashboard"):
            self.win.go(key)
            self.win._nav_clicked(self.win.nav_groups[0])
            self.assertTrue(all(g.isExpanded() for g in self.win.nav_groups))

    def test_no_action_hides_in_a_menu(self):
        from PySide6.QtWidgets import QPushButton
        for key in PAGES:
            self.win.go(key)
            self.assertEqual([b.text() for b in self.win.pages[key].findChildren(QPushButton) if b.menu()], [])

    def test_read_only_connection_blocks_changes(self):
        p = self.ctx.config.get_profile("Test")
        p["read_only"] = True
        try:
            with mock.patch("app.ui.widgets.show_error") as e:
                self.assertFalse(self.win.pages.get("users", self.win.stack.currentWidget()).allow_change("Drop user"))
            e.assert_called_once()
        finally:
            p["read_only"] = False

    def test_buttons_need_a_selection(self):
        self.win.go("containers")
        p = self.win.pages["containers"]
        base = dict(oracle="12c", storage="volume", mounts_text="", networks="", started="", id="1")
        p.table.set_rows([])
        start, stop = (next(b for b, _ in p.table._needs if b.text() == x) for x in ("Start", "Stop"))
        p._fill([dict(base, name="a", status="running"), dict(base, name="b", status="exited", id="2")])
        self.assertFalse(start.isEnabled() or stop.isEnabled())
        p.table.table.selectRow(0)
        self.assertEqual((start.isEnabled(), stop.isEnabled()), (False, True))
        p.table.table.selectRow(1)
        self.assertEqual((start.isEnabled(), stop.isEnabled()), (True, False))

    def test_page_without_connection_says_what_to_do(self):
        self.win.go("users")
        p = self.win.pages["users"]
        self.spin(3, lambda: p.is_blocked)
        self.assertTrue(p.is_blocked and p.blocked.isVisible())
        self.assertFalse(p.content.isVisible())
        p.fine()   # connected
        self.assertTrue(p.content.isVisible() and not p.blocked.isVisible())
        p.problem(ValueError("one request failed"))   # what was read stays on screen
        self.assertTrue(p.content.isVisible() and "one request failed" in p.sub.text())

    def test_warning_only_for_containers_that_hold_a_database(self):
        self.win.go("containers")
        p = self.win.pages["containers"]
        c = dict(oracle="12c", storage="container", mounts_text="", networks="", started="", id="1", name="x")
        p._fill([dict(c, status="created")])
        self.assertFalse(p.warn.isVisible())
        p._fill([dict(c, status="exited")])
        self.assertTrue(p.warn.isVisible())

    def test_dashboard_names_the_next_step(self):
        self.win.go("dashboard")
        p = self.win.pages["dashboard"]
        box = {"name": "none", "status": "exited"}
        state = lambda **k: {"engine": {"running": True}, "containers": [], "db": None, "db_error": "ORA-01017: refused", **k}
        p._next_step(state(engine={"running": False}))
        self.assertIn("Docker is not running", p.next_head.text())
        p._next_step(state(containers=[box]))
        self.assertIn("stopped", p.next_head.text())
        p._next_step(state())
        self.assertIn("password", p.next_head.text())
        p._next_step(state(db={"open_mode": "READ WRITE"}))
        self.assertEqual(p.next_button.text(), "Back up now")

    def test_failed_job_is_reported(self):
        def bad(job):
            raise JobFailed("it broke")
        n = len(self.win.notifications)
        self.ctx.jobs.submit("bad job", "test", bad)
        self.spin(3, lambda: len(self.win.notifications) > n)
        self.assertIn("it broke", self.win.notifications[-1]["text"])

    def test_restore_defaults_are_safe(self):
        self.win.go("restore")
        r = self.win.pages["restore"]
        o = r._options()
        self.assertEqual((o["table_exists_action"], o["drop_schema_before_restore"], o["new_user_dba"]), ("SKIP", False, False))

    def test_restore_to_another_server(self):
        from app.services import remote_restore
        old = self.ctx.active_name
        self.ctx.register_profile("Far", {"container": "", "host": "db.test", "service": "X", "username": "system", "password": "", "port": 1, "environment": "Local"})
        self.ctx.config.set_active_profile_name("Far")
        try:
            self.win.go("restore")
            r = self.win.pages["restore"]
            r.on_show()
            self.spin(1, lambda: "could not be reached" in r.server_note.text())
            self.assertFalse(r.server_box.isHidden())
            self.assertTrue(r.actions_["DROP"].isHidden() and r.drop.isHidden())
            r.folder.addItem("DPDUMP", "DPDUMP")
            r.on_server.setText("A.DMP")
            with mock.patch("app.ui.pages.backup_pages.confirm", return_value=False) as c, mock.patch.object(self.ctx.jobs, "submit") as submit, mock.patch.object(r.panel, "watch"):
                r._start()
                self.assertIn("db.test", c.call_args[0][2])
                submit.assert_not_called()
                c.return_value = True
                r._start()
                submit.assert_called_once()
            with mock.patch.object(remote_restore, "restore") as go:
                submit.call_args[0][2]("job")
            self.assertEqual((go.call_args[0][2], go.call_args[0][3], go.call_args[0][5]), ("DPDUMP", [], ["A.DMP"]))
        finally:
            r.on_server.clear()
            self.ctx.config.set_active_profile_name(old)
            r.on_show()
        self.assertTrue(r.server_box.isHidden())
        self.assertFalse(r.actions_["DROP"].isHidden())

    def test_backup_of_another_server_asks_before_sending_unprotected(self):
        import tempfile
        from app.services import remote_backup
        old = self.ctx.active_name
        self.ctx.register_profile("FarBackup", {"container": "", "host": "db.test", "service": "X", "username": "u", "password": "", "port": 1521, "environment": "Local"})
        self.ctx.config.set_active_profile_name("FarBackup")
        try:
            self.win.go("backup")
            b = self.win.pages["backup"]
            b.on_show()
            self.assertFalse(b.server_box.isHidden())
            self.assertFalse(b.parallel.isEnabled())
            b.folder.clear(), b.folder.addItem("DPDUMP", "DPDUMP")
            with tempfile.TemporaryDirectory() as d, mock.patch.object(self.ctx.jobs, "submit") as submit, mock.patch.object(b.panel, "watch"), \
                    mock.patch("app.ui.pages.backup_pages.confirm") as c:
                b.local.setText(d)
                c.side_effect = [True, False]       # start: yes. Send it unencrypted: no
                b._start()
                self.assertIn("not encrypted", c.call_args[0][1])
                submit.assert_not_called()
                c.side_effect = [True, True]
                b._start()
                c.side_effect, b.private = [True], True     # an encrypted connection needs no second question
                b._start()
                with mock.patch.object(remote_backup, "backup", return_value="x") as go:
                    for call in submit.call_args_list:
                        call[0][2]("job")
                self.assertEqual([x[0][5] for x in go.call_args_list], [True, False])
        finally:
            self.ctx.config.set_active_profile_name(old)
            self.win.pages["backup"].local.setText("")
            self.win.pages["backup"].on_show()
        self.assertTrue(self.win.pages["backup"].server_box.isHidden())
        self.assertTrue(self.win.pages["backup"].parallel.isEnabled())

    def test_encryption_of_a_connection_is_saved(self):
        self.win.go("connections")
        c = self.win.pages["connections"]
        c._fill("T", {"host": "h", "protocol": "TCPS", "wallet": "C:\\w"})
        self.assertEqual((c._data()["protocol"], c._data()["wallet"]), ("TCPS", "C:\\w"))
        c.tls.setChecked(False)
        self.assertEqual(c._data()["protocol"], "")

    def test_restore_with_drop_needs_the_typed_name(self):
        self.win.go("restore")
        r = self.win.pages["restore"]
        r.actions_["DROP"].setChecked(True)
        r.schemas["A.DMP"] = ["HR"]
        try:
            with mock.patch.object(r, "_file", return_value="A.DMP"), mock.patch("app.ui.pages.backup_pages.confirm_typed", return_value=False) as c, \
                    mock.patch.object(self.ctx.jobs, "submit") as submit:
                r._start()
            c.assert_called_once()
            self.assertIn("HR", c.call_args[0])
            submit.assert_not_called()
        finally:
            r.actions_["SKIP"].setChecked(True)

    def test_restore_refuses_a_schema_that_is_not_in_the_dump(self):
        self.win.go("restore")
        r = self.win.pages["restore"]
        r.schemas["B.DMP"] = ["HR"]
        r.mode.setCurrentIndex(1)
        r.names.setText("SALES")
        try:
            with mock.patch.object(r, "_file", return_value="B.DMP"), mock.patch("app.ui.pages.backup_pages.show_error") as e, mock.patch.object(self.ctx.jobs, "submit") as submit:
                r._start()
            self.assertIn("SALES", e.call_args[0][1])
            submit.assert_not_called()
        finally:
            r.mode.setCurrentIndex(0)
            r.names.clear()


if __name__ == "__main__":
    unittest.main()
