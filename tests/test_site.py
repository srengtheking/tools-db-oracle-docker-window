"""The documentation website: links, languages, downloads and safety. Needs no internet."""

import helpers  # first: isolates settings and credentials
import html
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        cls.url = "https://example.vercel.app/"
        cls.site = site.Site(cls.out, cls.releases, url=cls.url)
        cls.site.build()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, name):
        return (self.out / name).read_text(encoding="utf-8")

    def test_links_pictures_and_headings(self):
        self.assertEqual(site.check(self.site.data, self.url), [])

    def test_a_broken_link_is_found(self):
        page = b'<h1>x</h1><a href="no.html">x</a><a href="#no">x</a><a href="http://x.y">x</a><img src="n.png">'
        self.assertEqual(len(site.check({"x.html": page}, "https://x.y/")), 5)
        self.assertEqual(site.check({"a/x.html": b'<h1 id="k">x</h1><a href="../b.html#t">x</a><a href="/b.html">x</a><a href="#k">x</a>', "b.html": b'<h1 id="t">b</h1>'}, "https://x.y/"), [])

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

    def downloads(self, releases, metadata=None, lang="en"):
        with tempfile.TemporaryDirectory() as t:
            site.Site(Path(t), releases, metadata).downloads(lang)
            return next(Path(t).rglob("downloads.html")).read_text(encoding="utf-8")

    @staticmethod
    def rows(page):
        """{name of the installer: its row}, of the first table."""
        table = page[page.index("<tbody>"):page.index("</tbody>")]
        return {html.unescape(re.sub("<[^>]+>", "", (re.search(r"<strong>(.*?)</strong>", x) or re.search(r"<td[^>]*>(.*?)</td>", x)).group(1))): x for x in table.split("<tr")[1:]}

    def test_downloads_show_only_published_files(self):
        page = self.read("downloads.html")
        self.assertIn("TUFU-DB-Tools-2.0.0-rc.9-Windows-x64-Setup.exe", page)
        self.assertIn("a" * 64, page)
        self.assertNotIn("secret-draft", page)
        self.assertNotIn(".dmg\"", page)
        self.assertIn("No record", page)          # nobody wrote down a test of this version, so it does not say "tested"

    def test_each_installer_stands_for_itself(self):
        ends = [f[0] for f in json.loads((ROOT / "website" / "platforms.json").read_text(encoding="utf-8"))["files"][:5]]
        self.assertEqual(len(ends), 5)
        name = lambda end: f"TUFU-DB-Tools-2.0.0-{end}"
        for missing in ends:
            with self.subTest(missing):
                rows = self.rows(self.downloads([release("v2.0.0", *[name(e) for e in ends if e != missing])]))
                self.assertEqual(len(rows), 5)
                absent = [k for k, x in rows.items() if "Not available" in x]
                self.assertEqual(len(absent), 1, absent)
                self.assertNotIn("href", rows[absent[0]])
                self.assertEqual(sum(name(e) in x for x in rows.values() for e in ends if e != missing), 4)
        rows = self.rows(self.downloads([release("v2.0.0", name(ends[0]), "TUFU-DB-Tools-1.9.0-Windows-x64.msi", "Evil-Windows-x64.msi")]))
        self.assertIn("Not available", rows["Windows, MSI"])         # a file of another version does not count

    def test_before_version_2_is_published(self):
        page = self.downloads([release("v1.0.0", "TUFU-DB-Tools-v1.0.0-windows.zip")])
        self.assertEqual(sum("Not available" in x for x in self.rows(page).values()), 5)
        self.assertIn("v1.0.0/TUFU-DB-Tools-v1.0.0-windows.zip", page)
        self.assertNotIn("releases/download/v2", page)

    def meta(self, mode="Development", **changes):
        e = {"filename": "TUFU-DB-Tools-2.0.0-Windows-x64.msi", "version": "2.0.0", "platform": "Windows", "architecture": "x64", "size": 50 << 20, "sha256": "a" * 64,
             "signing": {"mode": mode, "signer": "", "thumbprint": "", "timestamp": False}, "tested": "Windows 11", **changes}
        return {"2.0.0": {"version": "2.0.0", "artifacts": [e]}}

    def test_signature_only_from_verified_metadata(self):
        r = [release("v2.0.0", "TUFU-DB-Tools-2.0.0-Windows-x64.msi", "TUFU-DB-Tools-2.0.0-Windows-x64-Setup.exe")]
        for mode, text in (("None", "Not signed"), ("Development", "not publicly trusted"), ("Production", "Signed, public authority")):
            rows = self.rows(self.downloads(r, self.meta(mode)))
            self.assertIn(text, rows["Windows, MSI"])
            self.assertIn("Windows 11", rows["Windows, MSI"])
            self.assertIn("No record", rows["Windows, installer"])   # the entry of the MSI says nothing about the EXE
            self.assertNotIn("igned", re.sub("<[^>]+>|data-name=.[^>]+", "", rows["Windows, installer"]))
        self.assertIn("No record", self.rows(self.downloads(r))["Windows, MSI"])

    def test_wrong_metadata_stops_the_build(self):
        r = [release("v2.0.0", "TUFU-DB-Tools-2.0.0-Windows-x64.msi")]
        for bad in (self.meta(sha256="b" * 64), self.meta(size=1), self.meta(version="2.0.1"), self.meta("Trusted"), {"2.0.0": {**self.meta()["2.0.0"], "version": "2.0.1"}}):
            with self.assertRaises(SystemExit):
                self.downloads(r, bad)

    def test_downloads_refuse_other_places(self):
        with self.assertRaises(SystemExit):
            self.downloads([release("v2.0.0", "TUFU-DB-Tools-2.0.0-Windows-x64.msi", host="https://example.com")])

    def test_drafts_never_reach_the_repository(self):
        kept = site.trim([release("v3.0.0", "x", draft=True), {**release("v2.0.0", "y"), "author": {"login": "somebody"}}])
        self.assertEqual([r["tag_name"] for r in kept], ["v2.0.0"])
        self.assertNotIn("author", kept[0])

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

    def run_main(self, *args):
        with mock.patch("sys.argv", ["x", *map(str, args)]), mock.patch("builtins.print") as p:
            return site.main(), " ".join(str(c.args[0]) for c in p.call_args_list)

    def test_foreign_folder_is_not_touched(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t, "out")
            out.mkdir()
            (out / "mine.txt").write_text("x")
            with self.assertRaises(SystemExit):
                self.run_main("--out", out)
            self.assertEqual([p.name for p in out.iterdir()], ["mine.txt"])

    def test_making_it_again_keeps_other_files(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t, "public")
            self.assertEqual(self.run_main("--out", out)[0], 0)
            self.assertEqual(self.run_main("--out", out, "--check")[0], 0)
            (out / "google-verification.html").write_text("mine")
            (out / "index.html").write_text("old")
            (out / "about.html").unlink()
            (out / "docs" / "gone.html").write_text("a page of an older version")
            names = Path(t, "public.files.txt")
            names.write_text(names.read_text() + "docs/gone.html\n")
            code, text = self.run_main("--out", out, "--check")
            self.assertEqual(code, 1)
            for x in ("old: index.html", "missing: about.html", "it would be published: google-verification.html"):
                self.assertIn(x, text)
            self.assertEqual((out / "index.html").read_text(), "old")                # --check changes nothing
            self.assertEqual(self.run_main("--out", out)[0], 0)
            self.assertEqual((out / "google-verification.html").read_text(), "mine")
            self.assertFalse((out / "docs" / "gone.html").exists())
            self.assertTrue((out / "about.html").exists())
            (out / "robots.txt").write_text("my own")                               # now a file that is not on the list
            names.write_text(names.read_text().replace("robots.txt\n", ""))
            with self.assertRaises(SystemExit):
                self.run_main("--out", out)
            self.assertEqual((out / "robots.txt").read_text(), "my own")
            names.write_text("../outside.txt\n")
            Path(t, "outside.txt").write_text("keep")
            with self.assertRaises(SystemExit):
                self.run_main("--out", out)
            self.assertTrue(Path(t, "outside.txt").exists())

    def test_a_failed_build_changes_nothing(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(site, "check", return_value=["broken"]):
            out = Path(t, "public")
            self.assertEqual(self.run_main("--out", out)[0], 1)
            self.assertFalse(out.exists())


class TestVercel(unittest.TestCase):
    public = ROOT / "web" / "public"

    def test_the_committed_website_is_up_to_date(self):
        with mock.patch("sys.argv", ["x", "--check"]), mock.patch("builtins.print") as p:
            self.assertEqual(site.main(), 0, p.call_args_list)

    def test_only_kinds_of_files_that_belong_there(self):
        kinds = {p.suffix for p in self.public.rglob("*") if p.is_file()}
        self.assertLessEqual(kinds, {".html", ".css", ".js", ".json", ".jpg", ".png", ".xml", ".txt"})
        self.assertLess(sum(p.stat().st_size for p in self.public.rglob("*") if p.is_file()), 8 << 20)
        self.assertEqual({p.relative_to(self.public).as_posix() for p in self.public.rglob("*.json")}, {"search.json", "km/search.json"})

    def test_config(self):
        c = json.loads((ROOT / "web" / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual((c["framework"], c["buildCommand"], c["installCommand"], c["outputDirectory"], c["trailingSlash"]), (None, "", "", "public", True))
        self.assertFalse({"rewrites", "redirects", "routes", "functions", "env", "build"} & set(c))       # every address is a real file
        heads = {h["key"]: h["value"] for h in c["headers"][0]["headers"]}
        self.assertIn("default-src 'self'", heads["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", heads["Content-Security-Policy"])
        self.assertFalse((ROOT / "web" / "package.json").exists() or (ROOT / "web" / "api").exists())

    def test_addresses(self):
        url = json.loads((ROOT / "website" / "platforms.json").read_text(encoding="utf-8"))["url"]
        for page in ("index.html", "km/docs/ora-01017.html"):
            self.assertIn(f'<link rel="canonical" href="{url}{page}">', (self.public / page).read_text(encoding="utf-8"))
        lost = (self.public / "404.html").read_text(encoding="utf-8")
        self.assertIn('href="/style.css"', lost)              # a missing page can be at any depth
        self.assertIn('src="/site.js"', lost)

    def test_privacy_page_is_true(self):
        """What the page promises about the website and about updates."""
        code = "".join((ROOT / "website" / f).read_text(encoding="utf-8") for f in ("site.js", "theme.js"))
        self.assertNotRegex(code, r"cookie|sendBeacon|XMLHttpRequest|https?:")
        self.assertEqual(set(re.findall(r'save\("(\w+)"', code)), {"theme", "os", "side"})
        for f in (ROOT / "app").rglob("*.py"):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"urllib\.request|http\.client|import requests", f.name)


if __name__ == "__main__":
    unittest.main()
