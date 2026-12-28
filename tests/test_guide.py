"""The user guide: content, search, help for the page that is open, and the welcome page."""

import helpers  # first: isolates settings and credentials
import re
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QUrl
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QApplication, QLabel

from app.core.context import AppContext
from app.services import guide
from app.ui.main_window import NAV, PAGES, MainWindow
from app.ui.pages import start_page
from app.ui.pages.guide_page import PictureDialog
from helpers import FakeDocker

ERRORS = "ORA-01017 ORA-01034 ORA-01078 ORA-12154 ORA-12514 ORA-12541 ORA-00257 ORA-01653 ORA-39171 LRM-00109".split()
PROBLEMS = "docker-not-running image-not-found image-architecture port-in-use permission-denied disk-space container-startup".split() + [e.lower() for e in ERRORS]


class TestContent(unittest.TestCase):
    def test_no_broken_link_picture_or_page(self):
        self.assertEqual(guide.problems(page_keys=set(PAGES)), [])

    def test_every_problem_has_the_same_five_parts(self):
        for key in PROBLEMS:
            with self.subTest(key):
                self.assertEqual([h for _, h in guide.library()[key].headings], ["Meaning", "Possible causes", "Check safely", "Solution", "In TUFU DB Tools"])

    def test_no_dangerous_commands(self):
        """Code that a reader copies never deletes, and never forces anything."""
        bad = re.compile(r"\brm\s+-|docker\s+(system|volume|container|image)\s+(prune|rm)|--force|\bDROP\b|\bTRUNCATE\b|spctl|Set-ExecutionPolicy|Import-Certificate|xattr", re.I)
        for lang in ("en", "km"):
            for x in guide.library(lang).topics.values():
                style = guide.Style(lang)
                guide.render(x.body, style)
                for code in style.codes:
                    self.assertIsNone(bad.search(code), f"{lang}/{x.id}: {code}")

    def test_search_finds_codes_in_every_spelling(self):
        lib = guide.library()
        for text in ("ORA-01017", "ora 1017", "ora1017", "ORA-1017", "01017"):
            self.assertEqual(lib.search(text)[0][0].id, "ora-01017", text)
        self.assertEqual(lib.search("lrm-00109")[0][0].id, "lrm-00109")
        self.assertEqual(lib.search("port is already allocated")[0][0].id, "port-in-use")
        self.assertEqual(lib.search("qqqxyz"), [])
        self.assertEqual(lib.search("  "), [])
        self.assertEqual(guide.library("km").search("ORA-12514")[0][0].id, "ora-12514")

    def test_khmer_has_every_topic(self):
        en, km = guide.library(), guide.library("km")
        self.assertEqual(set(en.topics), set(km.topics))
        self.assertTrue(all(re.search("[\u1780-\u17ff]", x.title) for x in km.topics.values()))
        self.assertEqual(km["connections"].open, "connections")

    def test_khmer_says_the_same(self):
        """Every topic is translated, with the same commands, links, pictures and sections. A person checks the language itself."""
        code = lambda x: re.findall(r"(?ms)^\s*```.*?^\s*```", x.body)
        names = lambda x: set(re.findall(r"`([^`\n]+)`", re.sub(r"(?ms)^\s*```.*?^\s*```", "", x.body)))
        for key, a in guide.library().topics.items():
            b = guide.library("km")[key]
            with self.subTest(key):
                self.assertEqual(b.lang, "km")
                self.assertGreater(len(re.findall("[\u1780-\u17ff]", b.body)), 200)
                self.assertEqual(code(a), code(b))
                self.assertLessEqual(names(a), names(b))
                self.assertEqual(sorted(re.findall(r"\]\(([^)]+)\)", a.body)), sorted(re.findall(r"\]\(([^)]+)\)", b.body)))
                self.assertEqual(len(a.headings), len(b.headings))
                self.assertEqual(a.body.count("[!WARNING]"), b.body.count("[!WARNING]"))

    def test_a_topic_without_translation_stays_english(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            for lang, text in (("en", "---\ntitle: A\ncategory: start\n---\nEnglish"), ("km", "---\ntitle: \u1780\n---\n")):
                Path(t, lang).mkdir(), Path(t, lang, "a.md").write_text(text, encoding="utf-8")
            x = guide.Library("km", Path(t))["a"]
            self.assertEqual((x.title, x.lang, x.body), ("\u1780", "en", "English"))

    def test_html_is_escaped(self):
        out = guide.render("A <script>alert(1)</script> & `<b>`\n\n```sql\nSELECT '<x>' FROM dual;\n```\n", guide.Style("en"))
        self.assertNotIn("<script>", out)
        self.assertNotIn("<x>", out)


class TestHelp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.ctx = AppContext(legacy_config=Path("no-such-file"))
        cls.ctx.docker = FakeDocker()
        cls.ctx.register_profile("Guide test", {"container": "none", "service": "ORCL", "username": "system", "password": "", "port": 1, "environment": "Local"})
        cls.ctx.config.set_active_profile_name("Guide test")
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

    @property
    def page(self):
        return self.win.pages["guide"]

    def test_f1_opens_the_guide_of_the_page_and_goes_back(self):
        for key, topic in {"backup": "backup", "sql": "sql-workspace", "create": "first-container", "scheduler": "scheduler", "charset": "khmer-unicode", "volumes": "storage-safety"}.items():
            with self.subTest(key):
                self.win.go(key)
                self.win.help()
                self.assertEqual((self.win.current[0], self.page.topic.id), ("guide", topic))
                self.win.help()
                self.assertEqual(self.win.current[0], key)

    def test_every_page_has_help(self):
        lib = guide.library()
        self.assertEqual([k for k in PAGES if k not in ("guide", "jobs") and not lib.for_page(k)], [])

    def test_menu_entries_open_their_topic(self):
        for title, _, key, args in next(items for group, items in NAV if group == "Help and Support"):
            if args:
                self.win.go(key, **args)
                self.assertEqual(self.page.topic.id, args["topic"])
                self.assertEqual(self.win.nav.currentItem().text(0), title)

    def test_open_feature_only_navigates(self):
        self.win.go("guide", topic="backup")
        with mock.patch.object(self.ctx.jobs, "submit") as submit:
            self.page._open_feature()
        submit.assert_not_called()
        self.assertEqual(self.win.current[0], "backup")

    def test_every_topic_can_be_shown_on_both_systems(self):
        self.win.go("guide")
        for key in guide.library().topics:
            for name in ("windows", "macos"):
                self.page._show_os = name
                self.page.show_topic(key)
                self.assertGreater(len(self.page.view.toPlainText()), 100, key)
        self.page.show_topic("connections")
        self.assertIn("macOS Keychain", self.page.view.toPlainText())
        self.assertNotIn("Windows Credential Manager", self.page.view.toPlainText())

    def test_search_links_bookmarks_and_reading_on(self):
        self.win.go("guide", topic="welcome")
        p = self.page
        p.find.setText("ora 12514")
        p._first_hit()
        self.assertEqual(p.topic.id, "ora-12514")
        self.assertTrue(p.hits.isVisible() and not p.tree.isVisible())
        p.find.clear()
        p._search()
        self.assertTrue(p.tree.isVisible())
        p._link(QUrl("ora-01017"))
        self.assertEqual(p.topic.id, "ora-01017")
        p._bookmark()
        saved = self.ctx.settings["guide"]
        self.assertEqual((saved["bookmarks"], saved["last"], saved["recent"][:2]), (["ora-01017"], "ora-01017", ["ora-01017", "ora-12514"]))
        p._bookmark()
        self.assertEqual(self.ctx.settings["guide"]["bookmarks"], [])
        p._link(QUrl("copy:0"))
        self.assertIn("SELECT username", QApplication.clipboard().text())
        with mock.patch("app.ui.pages.guide_page.QDesktopServices.openUrl") as go:
            p._link(QUrl("file:///C:/Windows/notepad.exe"))
            p._link(QUrl("http://example.com"))
            go.assert_not_called()

    def test_guide_look_and_language_keep_sql(self):
        self.win.go("sql")
        tab = self.win.pages["sql"].tab()
        tab.editor.setPlainText("UPDATE t SET x = 1")
        session = tab.ws = mock.MagicMock()
        try:
            self.win.help()
            self.win.set_look(save=False, style="glass", color_mode="light")
            self.win.set_language("km")
            self.win.go("guide")
            self.assertEqual(self.page.lib.lang, "km")
            self.win.go("sql")
            self.assertIs(self.win.pages["sql"].tab(), tab)
            self.assertEqual(tab.editor.toPlainText(), "UPDATE t SET x = 1")
            self.assertIs(tab.ws, session)
            self.assertEqual([c for c in session.mock_calls if "__bool__" not in str(c)], [])     # nothing was committed, rolled back or run
        finally:
            tab.ws = None
            self.win.set_language("en")
            self.win.set_look(save=False, style="solid", color_mode="dark")

    def test_narrow_window_hides_the_third_column(self):
        self.win.go("guide")
        self.page.resize(900, 600)
        self.assertTrue(self.page.right.isHidden())
        self.page.resize(1200, 600)
        self.assertFalse(self.page.right.isHidden())

    def test_list_of_topics_can_be_hidden_and_hides_in_a_small_window(self):
        self.win.go("guide")
        page = self.page
        page.show_topic("connections")
        self.win.resize(1500, 900), self.spin()
        self.assertFalse(page.left.isHidden())
        page.list_b.click()
        self.assertTrue(page.left.isHidden())
        self.assertFalse(self.ctx.settings["guide"]["list"])
        page.list_b.click()
        self.assertFalse(page.left.isHidden())
        page._narrow = None
        with mock.patch.object(type(page), "width", return_value=600):
            page.resizeEvent(QResizeEvent(page.size(), page.size()))
            self.assertTrue(page.left.isHidden())
            page._find()                            # searching brings it back
            self.assertFalse(page.left.isHidden())
        self.assertTrue(self.ctx.settings["guide"]["list"])     # a small window does not change the user's choice
        page.resizeEvent(QResizeEvent(page.size(), page.size()))

    def test_a_click_enlarges_a_picture(self):
        self.win.go("guide")
        page = self.page
        page.show_topic("connections")
        self.assertIn('href="picture:connections.jpg"', page.view.toHtml())
        seen = []
        with mock.patch.object(PictureDialog, "exec", lambda d: seen.append(d)):
            page._link(QUrl("picture:connections.jpg"))
        d = seen[0]
        d.show(), self.spin()
        self.assertFalse(d.pixmap.isNull())
        d.resize(700, 500), self.spin()
        self.assertLess(d.picture.pixmap().deviceIndependentSize().width(), d.pixmap.width())
        d.size_b.click()
        self.assertEqual(d.picture.pixmap().size(), d.pixmap.size())
        d.close()

    def test_welcome_only_for_new_users(self):
        s = self.ctx.settings
        s.data["onboarding"] = None
        self.win.go("dashboard")
        # Other test files use the same folder: their jobs and passwords must not count here
        with mock.patch.object(self.ctx.store, "jobs", return_value=[]), mock.patch.object(self.ctx.config, "get_all_profiles", return_value={}), mock.patch.object(self.ctx.config, "imported_from", None):
            self.win.first_start()
        self.assertEqual(self.win.current[0], "start")
        self.win.go("dashboard")
        self.win.first_start()          # the second start
        self.assertEqual(self.win.current[0], "dashboard")
        s.data["onboarding"] = None
        with mock.patch.object(self.ctx.store, "jobs", return_value=[{"id": 1}]):
            self.win.first_start()      # an update for somebody with a history
        self.assertEqual(self.win.current[0], "dashboard")

    def test_checklist_shows_only_what_was_checked(self):
        self.ctx.settings.data.update(onboarding={"query": False}, guide={"recent": []})
        with mock.patch.object(self.ctx.docker, "images", return_value=[{"ref": "x/oracle12c:t", "oracle": "12c"}]), mock.patch.object(start_page.ora, "check") as login:
            r = start_page.measure(self.ctx)
            login.assert_not_called()       # no password is saved
            self.assertEqual({k: v[0] for k, v in r.items()}, {"docker": True, "image": True, "container": False, "login": False, "query": False, "backup": False})
            off = {"running": False, "error": "not found"}
            with mock.patch.object(self.ctx.docker, "engine_info", return_value=off):
                self.assertFalse(start_page.measure(self.ctx)["docker"][0])
                with mock.patch.object(self.ctx, "profile", return_value={"name": "Server", "container": "", "password": "x"}):
                    login.side_effect = start_page.ora.OracleError("ORA-01017: refused")
                    r = start_page.measure(self.ctx)
                    self.assertEqual([r[k][0] for k in ("docker", "image", "container", "login")], [None, None, None, False])


if __name__ == "__main__":
    unittest.main()
