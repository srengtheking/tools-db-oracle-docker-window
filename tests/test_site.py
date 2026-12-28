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
        cls.releases = [release("v9.9.9", "secret-draft-Windows-x64.msi", draft=True), release("v2.0.0-rc.9", "TUFU-DB-Tools-2.0.0-rc.9-Windows-x64-Setup.exe", "SHA256SUMS.txt")]
        cls.url = "https://example.vercel.app/"
        cls.site = site.Site(cls.releases, url=cls.url)
        cls.site.build()

    def test_a_broken_link_is_found(self):
        page = b'<h1>x</h1><a href="no.html">x</a><a href="#no">x</a><a href="http://x.y">x</a><img src="n.png">'
        self.assertEqual(len(site.check({"x.html": page}, "https://x.y/")), 5)
        self.assertEqual(site.check({"a/x.html": b'<h1 id="k">x</h1><a href="../b.html#t">x</a><a href="/b.html">x</a><a href="#k">x</a>', "b.html": b'<h1 id="t">b</h1>'}, "https://x.y/"), [])

    def test_every_page_in_both_languages(self):
        names = {k: {p["path"] for p in self.site.pages if p["lang"] == k} for k in ("en", "km")}
        self.assertEqual(names["en"] - {"404.html"}, names["km"])
        for t in guide.library("en").topics:
            self.assertIn(f"docs/{t}.html", names["en"])
        self.assertEqual(len(self.site.pages), len({(p["lang"], p["path"]) for p in self.site.pages}))

    def test_every_view_exists_in_react(self):
        views = {p["view"] for p in self.site.pages}
        self.assertEqual(views, {p.stem for p in (ROOT / "web" / "src" / "pages").glob("*.jsx")})

    def test_links_inside_the_texts(self):
        """From the top of the website, because the page of a missing address can have any depth."""
        files = {("km/" if p["lang"] == "km" else "") + p["path"] for p in self.site.pages} | set(self.site.data)
        for p in self.site.pages:
            for target in re.findall(r'(?:href|src)="([^"#]+)', p["props"].get("html", "")):
                with self.subTest(p["path"], target=target):
                    self.assertTrue(target.startswith("https://") or (target.startswith("/") and target[1:] in files))
                    self.assertFalse(p["lang"] == "km" and target.startswith("/docs/"), "leaves the Khmer pages")
        inside = site.Site([], url="https://example.com/part/")
        inside.docs("km")
        self.assertIn('href="/part/km/docs/', "".join(p["props"].get("html", "") for p in inside.pages))

    def test_both_languages_have_the_same_texts(self):
        text = json.loads((ROOT / "website" / "text.json").read_text(encoding="utf-8"))
        self.assertEqual(set(text["en"]), set(text["km"]))
        self.assertEqual([w[0] for w in text["en"]["ways"]], [w[0] for w in text["km"]["ways"]])
        self.assertEqual(len(text["en"]["care"]), len(text["km"]["care"]))

    def test_search_data(self):
        for folder in ("", "km/"):
            data = json.loads(self.site.data[folder + "search.json"])
            self.assertEqual(len(data), len(guide.library("en").topics))
            have = {p["path"] for p in self.site.pages}
            self.assertTrue(all(d["url"] in have and d["text"] for d in data))

    @staticmethod
    def downloads(releases, metadata=None, lang="en"):
        made = site.Site(releases, metadata)
        made.downloads(lang)
        return made.pages[0]["props"]["releases"]

    @staticmethod
    def rows(releases):
        """{name of the installer: its row}, of the first table."""
        return {r["name"]: r for r in releases[0]["rows"]}

    def test_downloads_show_only_published_files(self):
        page = json.dumps(self.downloads(self.releases))
        self.assertIn("TUFU-DB-Tools-2.0.0-rc.9-Windows-x64-Setup.exe", page)
        self.assertIn("a" * 64, page)
        self.assertNotIn("secret-draft", self.site.data["site.json"].decode("utf-8"))
        self.assertNotIn(".dmg", page)
        row = self.rows(self.downloads(self.releases))["Windows, installer"]
        self.assertEqual((row["tested"], row["proven"]), ("No record", False))          # nobody wrote down a test of this version

    def test_each_installer_stands_for_itself(self):
        ends = [f[0] for f in json.loads((ROOT / "website" / "platforms.json").read_text(encoding="utf-8"))["files"][:5]]
        self.assertEqual(len(ends), 5)
        name = lambda end: f"TUFU-DB-Tools-2.0.0-{end}"
        for missing in ends:
            with self.subTest(missing):
                rows = self.rows(self.downloads([release("v2.0.0", *[name(e) for e in ends if e != missing])]))
                self.assertEqual(len(rows), 5)
                self.assertEqual([r for r in rows.values() if "url" not in r], [{"name": next(n for e, n in json.loads((ROOT / "website" / "platforms.json").read_text(encoding="utf-8"))["files"] if e == missing)}])
                self.assertEqual({r["file"] for r in rows.values() if "url" in r}, {name(e) for e in ends if e != missing})
        rows = self.rows(self.downloads([release("v2.0.0", name(ends[0]), "TUFU-DB-Tools-1.9.0-Windows-x64.msi", "Evil-Windows-x64.msi")]))
        self.assertNotIn("url", rows["Windows, MSI"])         # a file of another version does not count

    def test_before_version_2_is_published(self):
        page = self.downloads([release("v1.0.0", "TUFU-DB-Tools-v1.0.0-windows.zip")])
        self.assertEqual([r for r in page[0]["rows"] if "url" in r], [])
        self.assertEqual(len(page[0]["rows"]), 5)
        self.assertIn("v1.0.0/TUFU-DB-Tools-v1.0.0-windows.zip", page[1]["rows"][0]["url"])

    def meta(self, mode="Development", **changes):
        e = {"filename": "TUFU-DB-Tools-2.0.0-Windows-x64.msi", "version": "2.0.0", "platform": "Windows", "architecture": "x64", "size": 50 << 20, "sha256": "a" * 64,
             "signing": {"mode": mode, "signer": "", "thumbprint": "", "timestamp": False}, "tested": "Windows 11", **changes}
        return {"2.0.0": {"version": "2.0.0", "artifacts": [e]}}

    def test_signature_only_from_verified_metadata(self):
        r = [release("v2.0.0", "TUFU-DB-Tools-2.0.0-Windows-x64.msi", "TUFU-DB-Tools-2.0.0-Windows-x64-Setup.exe")]
        for mode, text in (("None", "Not signed"), ("Development", "not publicly trusted"), ("Production", "Signed, public authority")):
            rows = self.rows(self.downloads(r, self.meta(mode)))
            self.assertIn(text, rows["Windows, MSI"]["signature"])
            self.assertIn("Windows 11", rows["Windows, MSI"]["tested"])
            self.assertEqual((rows["Windows, installer"]["signature"], rows["Windows, installer"]["tested"]), ("No record", "No record"))   # the entry of the MSI says nothing about the EXE
        self.assertEqual(self.rows(self.downloads(r))["Windows, MSI"]["signature"], "No record")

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

    def test_finished_pages_are_checked(self):
        """The rules of --check-pages, which CI uses after "npm run build"."""
        made = mock.Mock(url="https://x.y/", pages=[{"lang": "en", "path": "a.html"}])
        head = '<!doctype html><html lang="en"><head><meta content="default-src \'self\'"><link rel="canonical" href="https://x.y/a.html"><script src="/t.js"></script></head>'
        good = {"a.html": f'{head}<h1>x</h1><script type="application/json" id="page">{{"a":"onclick=\\"x\\" style="}}</script>'.encode(), "t.js": b""}
        # the address of the page itself is not on this computer's list of links
        self.assertEqual(site.check_pages(good, made), [])
        for extra in ('<script>alert(1)</script>', '<p onclick="x()">x</p>', '<p style="color:red">x</p>', '<script src="https://a.b/c.js"></script>', '<link rel="stylesheet" href="https://a.b/c.css">'):
            with self.subTest(extra):
                self.assertEqual(site.check_pages({**good, "a.html": good["a.html"] + extra.encode()}, made), ["a.html: code in the page, or something from another server"])
        self.assertIn("missing: a.html", site.check_pages({"t.js": b""}, made))
        self.assertIn("unknown page: b.html", site.check_pages({**good, "b.html": good["a.html"]}, made))
        self.assertIn("does not belong into the website: *.map", site.check_pages({**good, "t.map": b""}, made))
        self.assertIn("s.css: loads something", site.check_pages({**good, "s.css": b"@import 'x'"}, made))
        self.assertIn("a.html: wrong language or address", site.check_pages({**good, "a.html": good["a.html"].replace(b'lang="en"', b'lang="km"')}, made))

    def test_code_is_escaped(self):
        style = site.WebStyle("en", "/", "", {"copy": "Copy"})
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
            out = Path(t, "content")
            self.assertEqual(self.run_main("--out", out)[0], 0)
            self.assertEqual(self.run_main("--out", out, "--check")[0], 0)
            (out / "mine.json").write_text("mine")
            (out / "search.json").write_text("old")
            (out / "icon.png").unlink()
            (out / "images" / "gone.jpg").write_text("a picture of an older version")
            names = Path(t, "content.files.txt")
            names.write_text(names.read_text() + "images/gone.jpg\n")
            code, text = self.run_main("--out", out, "--check")
            self.assertEqual(code, 1)
            for x in ("old: search.json", "missing: icon.png", "it does not belong there: mine.json"):
                self.assertIn(x, text)
            self.assertEqual((out / "search.json").read_text(), "old")                # --check changes nothing
            self.assertEqual(self.run_main("--out", out)[0], 0)
            self.assertEqual((out / "mine.json").read_text(), "mine")
            self.assertFalse((out / "images" / "gone.jpg").exists())
            self.assertTrue((out / "icon.png").exists())
            (out / "km" / "search.json").write_text("my own")                               # now a file that is not on the list
            names.write_text(names.read_text().replace("km/search.json\n", ""))
            with self.assertRaises(SystemExit):
                self.run_main("--out", out)
            self.assertEqual((out / "km" / "search.json").read_text(), "my own")
            names.write_text("../outside.txt\n")
            Path(t, "outside.txt").write_text("keep")
            with self.assertRaises(SystemExit):
                self.run_main("--out", out)
            self.assertTrue(Path(t, "outside.txt").exists())

    def test_a_failed_build_changes_nothing(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(guide, "problems", return_value=["broken"]):
            out = Path(t, "content")
            with self.assertRaises(SystemExit):
                self.run_main("--out", out)
            self.assertFalse(out.exists())


class TestVercel(unittest.TestCase):
    web = ROOT / "web"

    def test_the_committed_content_is_up_to_date(self):
        with mock.patch("sys.argv", ["x", "--check"]), mock.patch("builtins.print") as p:
            self.assertEqual(site.main(), 0, p.call_args_list)

    def test_only_kinds_of_files_that_belong_there(self):
        names = [p for p in (self.web / "content").rglob("*") if p.is_file()]
        self.assertLessEqual({p.suffix for p in names}, {".json", ".jpg", ".png"})
        self.assertLess(sum(p.stat().st_size for p in names), 6 << 20)
        self.assertEqual({p.relative_to(self.web / "content").as_posix() for p in names if p.suffix == ".json"}, {"site.json", "search.json", "km/search.json"})

    def test_config(self):
        c = json.loads((self.web / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual((c["framework"], c["installCommand"], c["buildCommand"], c["outputDirectory"], c["trailingSlash"]), ("vite", "npm ci", "npm run build", "dist", True))
        self.assertFalse({"rewrites", "redirects", "routes", "functions", "env", "build"} & set(c))       # every address is a real file
        heads = {h["key"]: h["value"] for h in c["headers"][0]["headers"]}
        self.assertIn("default-src 'self'", heads["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", heads["Content-Security-Policy"])
        self.assertFalse((self.web / "api").exists())

    def test_packages(self):
        """Only React reaches the visitor, and every version is fixed."""
        p, lock = (json.loads((self.web / f).read_text(encoding="utf-8")) for f in ("package.json", "package-lock.json"))
        self.assertEqual(set(p["dependencies"]), {"react", "react-dom"})
        for name, version in {**p["dependencies"], **p["devDependencies"]}.items():
            self.assertRegex(version, r"^\d+\.\d+\.\d+$", name)
        for name, x in lock["packages"].items():
            if name:
                self.assertTrue(x["resolved"].startswith("https://registry.npmjs.org/") and x["integrity"].startswith("sha512-"), name)
        self.assertFalse({"preinstall", "install", "postinstall", "prepare"} & set(p["scripts"]))

    def test_privacy_page_is_true(self):
        """What the page promises about the website and about updates."""
        code = "".join(f.read_text(encoding="utf-8") for f in [*(self.web / "src").rglob("*.js*"), self.web / "public" / "theme.js"])
        self.assertNotRegex(code, r"cookie|sendBeacon|XMLHttpRequest|https?:")
        self.assertEqual(re.findall(r"fetch\((.*?)\)\.", code), ['link("search.json")'])
        self.assertEqual(set(re.findall(r'save\("(\w+)"', code)), {"theme", "os", "side"})
        for f in (ROOT / "app").rglob("*.py"):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"urllib\.request|http\.client|import requests", f.name)


if __name__ == "__main__":
    unittest.main()
