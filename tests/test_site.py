"""The documentation website: links, languages, downloads and safety. Needs no internet."""

import helpers  # first: isolates settings and credentials
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

from app.services import guide

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build-site.py")
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)


def release(tag, *assets, draft=False, host=site.REPO):
    return {"tag_name": tag, "name": f"TUFU DB Tools {tag}", "draft": draft, "prerelease": "-" in tag, "published_at": "2026-12-28T00:00:00Z", "html_url": f"{site.REPO}/releases/tag/{tag}",
            "assets": [{"name": a, "size": 50 << 20, "digest": "sha256:" + "a" * 64, "browser_download_url": f"{host}/releases/download/{tag}/{a}"} for a in assets]}


class TestSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.releases = [release("v9.9.9", "secret-draft-Windows-x64.msi", draft=True), release("v2.0.0-rc.9", "TUFU-DB-Tools-2.0.0-rc.9-Windows-x64-Setup.exe", "SHA256SUMS.txt")]
        site.Site(cls.out, cls.releases).build()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, name):
        return (self.out / name).read_text(encoding="utf-8")

    def test_links_pictures_and_headings(self):
        self.assertEqual(site.check(self.out), [])

    def test_a_broken_link_is_found(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "x.html").write_text('<h1>x</h1><a href="no.html">x</a><a href="#no">x</a><a href="http://x.y">x</a><img src="n.png">')
            self.assertEqual(len(site.check(Path(t))), 5)

    def test_both_languages_have_every_page(self):
        names = {p.relative_to(self.out).as_posix() for p in self.out.rglob("*.html")}
        english = {n for n in names if not n.startswith("km/")} - {"404.html"}
        self.assertEqual({f"km/{n}" for n in english}, names - english - {"404.html"})
        for t in guide.library("en").topics:
            self.assertIn(f"docs/{t}.html", english)
        self.assertIn('<html lang="km">', self.read("km/index.html"))

    def test_both_languages_have_the_same_texts(self):
        text = json.loads((ROOT / "website" / "text.json").read_text(encoding="utf-8"))
        self.assertEqual(set(text["en"]), set(text["km"]))
        self.assertEqual([w[0] for w in text["en"]["ways"]], [w[0] for w in text["km"]["ways"]])
        self.assertEqual(len(text["en"]["care"]), len(text["km"]["care"]))

    def test_search_data(self):
        for folder in ("", "km/"):
            data = json.loads(self.read(folder + "search.json"))
            self.assertEqual(len(data), len(guide.library("en").topics))
            self.assertTrue(all((self.out / folder / d["url"]).is_file() and d["text"] for d in data))

    def test_downloads_show_only_published_files(self):
        page = self.read("downloads.html")
        self.assertIn("TUFU-DB-Tools-2.0.0-rc.9-Windows-x64-Setup.exe", page)
        self.assertIn("a" * 64, page)
        self.assertNotIn("secret-draft", page)
        self.assertNotIn(".dmg\"", page)
        self.assertIn("Not published yet: Windows", page.replace("macOS, Apple Silicon, macOS, Intel", "Windows"))
        self.assertIn("No record", page)          # nobody wrote down a test of this version, so it does not say "tested"

    def test_downloads_refuse_other_places(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SystemExit):
                site.Site(Path(t), [release("v2.0.0", "x-Windows-x64.msi", host="https://example.com")]).downloads("en")

    def test_no_foreign_requests_and_no_inline_code(self):
        for p in self.out.rglob("*.html"):
            text = p.read_text(encoding="utf-8")
            self.assertIn("default-src 'self'", text)
            self.assertNotRegex(text, r'<script(?! src="[^":]+")|\son\w+="|\sstyle="|(?:src|<link[^>]+stylesheet[^>]+href)="https?:', p.name)
        self.assertNotRegex(self.read("style.css"), r"url\(|@import")

    def test_code_is_escaped(self):
        style = site.WebStyle("en", "", "", {})
        self.assertEqual(style.colour("sql", "SELECT '<b>' -- a & b"), '<span class="k">SELECT</span> <span class="s">&#x27;&lt;b&gt;&#x27;</span> <span class="c">-- a &amp; b</span>')
        self.assertNotIn("<script", guide.render("x <script>alert(1)</script> `<script>`", style))

    def test_foreign_folder_is_not_emptied(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            Path(t, "mine.txt").write_text("x")
            with mock.patch("sys.argv", ["x", "--out", t]), self.assertRaises(SystemExit):
                site.main()
            self.assertTrue(Path(t, "mine.txt").exists())


if __name__ == "__main__":
    unittest.main()
