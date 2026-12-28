"""
Prepares the content of the website (web/, made with React) from the texts of the project:

  python scripts/build-site.py                    make web/content again after a change of a text or a picture
  python scripts/build-site.py --check            only say whether web/content is up to date (CI does this)
  python scripts/build-site.py --update-releases  first ask GitHub which releases are published
  python scripts/build-site.py --check-pages DIR  check the finished pages, after "npm run build" in web/

The texts come from guide/ (the same files as in the program), website/ and CHANGELOG.md. Only the standard library is used.
Only files that this script made before are replaced or removed: web/content.files.txt is the list of them. Nothing is uploaded.

Downloads: website/releases.json is what GitHub said. How a file is signed comes from the release-metadata.json of that
release (website/metadata), and only when its SHA-256 is the one of the published file.
"""

import argparse
import hashlib
import html
import json
import posixpath
import re
import struct
import sys
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services import guide  # noqa: E402

SITE = ROOT / "website"
REPO = "https://github.com/srengtheking/tools-db-oracle-docker-window"
API = "https://api.github.com/repos/srengtheking/tools-db-oracle-docker-window/releases"
OUT = ROOT / "web" / "content"
WORDS = {"sql": "SELECT FROM WHERE AND OR IN ORDER BY GROUP UPDATE SET INSERT INTO VALUES DELETE CREATE TABLE ALTER GRANT READ WRITE ON TO DIRECTORY SYSTEM AS NOT NULL OPEN PLUGGABLE DATABASE VARCHAR2".split(),
         "bash": "docker git python cd shasum lsof exec inspect".split(), "powershell": "docker git python wsl Get-FileHash Get-AuthenticodeSignature Get-NetTCPConnection Format-List Select-Object".split()}
esc = lambda s: html.escape(str(s))


def size_of(path: Path):
    """(width, height) of a JPEG, so the page does not jump while it loads."""
    b, i = path.read_bytes(), 2
    while i < len(b):
        if b[i + 1] in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", b[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    raise ValueError(path)


def picture(src, alt):
    w, h = size_of(guide.folder() / "images" / src)
    return {"src": src, "alt": alt, "width": w, "height": h}


class WebStyle(guide.Style):
    """base: the address of the top folder, for example "/". folder: "" or "km/"."""

    def __init__(self, lang, base, folder, text):
        super().__init__(lang)
        self.base, self.folder, self.text = base, folder, text

    def link(self, target, text):
        if target.startswith("https://"):
            return f'<a href="{esc(target)}" rel="noopener">{text}</a>'
        topic, _, anchor = target.partition("#")
        return f'<a href="{self.base}{self.folder}docs/{topic}.html{"#" + anchor if anchor else ""}">{text}</a>'

    def image(self, src, alt):
        """A link to the picture, so it can be opened without JavaScript too. src/Html.jsx shows it in a window."""
        p, src = picture(src, alt), f"{self.base}images/{esc(src)}"
        return (f'<figure><a class="shot" href="{src}" title="{esc(self.text["enlarge"])}"><img src="{src}" alt="{alt}" width="{p["width"]}" height="{p["height"]}" loading="lazy"></a>'
                f'<figcaption>{alt}</figcaption></figure>')

    def code(self, language, text):
        return f'<div class="codebox">{super().code(language, text)}<button class="copy" type="button">{esc(self.text["copy"])}</button></div>'

    def colour(self, language, text):
        words = WORDS.get(language)
        if not words:
            return esc(text)
        comment = "--" if language == "sql" else "#"
        pattern = re.compile(rf"({re.escape(comment)}(?: [^\n]*|$))|('[^'\n]*'|\"[^\"\n]*\")|\b({'|'.join(map(re.escape, words))})\b", re.I if language == "sql" else 0)
        out, at = "", 0
        for m in pattern.finditer(text):
            out += esc(text[at:m.start()]) + f'<span class="{"cks"[0 if m.group(1) else 2 if m.group(2) else 1]}">{esc(m.group())}</span>'
            at = m.end()
        return out + esc(text[at:])


class Site:
    """What the pages say. How they look is in web/src."""
    LISTS = ("ways", "systems", "care", "features", "more", "cannot", "modes", "tests")     # texts that only some pages need

    def __init__(self, releases, metadata=None, url=""):
        """metadata: {version: the release-metadata.json of that release}"""
        self.releases, self.metadata = [r for r in releases or [] if not r["draft"]], metadata or {}
        self.text = json.loads((SITE / "text.json").read_text(encoding="utf-8"))
        self.platforms = json.loads((SITE / "platforms.json").read_text(encoding="utf-8"))
        self.url = url or self.platforms["url"]
        self.base = urlsplit(self.url).path
        self.pages = []      # [{lang, path, key, view, title, summary, props}]
        self.data = {}       # {name: content} of the files

    def put(self, name, content):
        self.data[name] = content.encode("utf-8") if isinstance(content, str) else content

    def style(self, lang, words=""):
        """words: the language of the buttons, when it is not the one of the text."""
        return WebStyle(lang, self.base, "km/" if (words or lang) == "km" else "", self.text[words or lang])

    def page(self, lang, path, key, view, title, summary="", **props):
        self.pages.append({"lang": lang, "path": path, "key": key, "view": view, "title": title, "summary": summary or self.text[lang]["description"], "props": props})

    def features(self, lang, only=()):
        return [{"image": picture(f"{image}.jpg", name), "name": name, "text": text, "topic": topic, "topicTitle": guide.library(lang)[topic].title}
                for image, name, text, topic in self.text[lang]["features"] if not only or image in only]

    def start(self, lang):
        x, r = self.text[lang], self.releases[0] if self.releases else None
        self.page(lang, "index.html", "index", "Home", "TUFU DB Tools – " + x["headline"].rstrip(".។"), picture=picture("dashboard.jpg", x["shot"]),
                  latest={"tag": r["tag_name"], "date": (r["published_at"] or "")[:10]} if r else None, version2=any(v["tag_name"].startswith("v2") for v in self.releases),
                  features=self.features(lang, ("create", "sql", "backup")), systems=x["systems"], care=x["care"], ways=x["ways"])
        self.page(lang, "features.html", "features", "Features", x["features_title"], features=self.features(lang), more=x["more"], cannot=x["cannot"])

    def text_page(self, lang, key):
        text = (SITE / "pages" / lang / f"{key}.md").read_text(encoding="utf-8")
        head, body = text.split("\n", 1)
        for target in re.findall(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)", text):
            if not target.startswith("https://") and target not in guide.library(lang).topics:
                raise SystemExit(f"website/pages/{lang}/{key}.md: no topic '{target}'")
        self.page(lang, f"{key}.html", key, "Article", re.fullmatch(r"# (.+)", head.strip()).group(1), html=guide.render(body, self.style(lang)))

    def docs(self, lang):
        x, lib = self.text[lang], guide.library(lang)
        short = lambda t: t and {"id": t.id, "title": t.title}
        self.page(lang, "docs/index.html", "docs", "Docs", x["docs_title"],
                  categories=[{"name": name, "topics": [{**short(t), "summary": t.summary} for t in topics]} for _, name, topics in lib.categories()])
        side = [{"key": key, "name": name, "topics": [short(t) for t in topics]} for key, name, topics in lib.categories()]
        for t in lib.topics.values():
            before, after = lib.beside(t.id)
            body = guide.render(t.body, self.style(t.lang, lang))
            self.page(lang, f"docs/{t.id}.html", "docs", "Topic", t.title, t.summary, id=t.id, lead=t.summary, category=t.category, categories=side, html=body, htmlLang=t.lang, systems='class="os ' in body,
                      headings=t.headings, related=[short(lib[k]) for k in t.related], before=short(before), after=short(after))
        index = [{"id": t.id, "title": t.title, "url": f"docs/{t.id}.html", "keys": f"{t.keywords} {t.summary}", "text": guide.text_of(t)} for t in lib.topics.values()]
        self.put("search.json" if lang == "en" else "km/search.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")))

    # ---- downloads
    def signature(self, version, asset):
        """The verified entry of exactly this file, or nothing. A record that contradicts GitHub stops the build."""
        data = self.metadata.get(version)
        if not data:
            return {}
        if data["version"] != version:
            raise SystemExit(f"The metadata of {version} says {data['version']}.")
        e = next((e for e in data["artifacts"] if e["filename"] == asset["name"]), None)
        if not e:
            return {}
        digest = (asset.get("digest") or "").removeprefix("sha256:")
        if e["version"] != version or e["size"] != asset["size"] or digest != e["sha256"] or e["signing"]["mode"] not in self.text["en"]["modes"]:
            raise SystemExit(f"The metadata of {asset['name']} does not belong to the file on GitHub.")
        return e

    def rows(self, lang, version, assets, wanted):
        """One row for each installer. Without "url" it does not exist: an EXE does not stand in for a missing MSI."""
        x, rows = self.text[lang], []
        for end, name in wanted:
            a = next((a for a in assets if a["name"] in (f"TUFU-DB-Tools-{version}-{end}", f"TUFU-DB-Tools-v{version}-{end}")), None)
            if not a:
                rows.append({"name": name})
                continue
            url, digest = a["browser_download_url"], (a.get("digest") or "").removeprefix("sha256:")
            if not url.startswith(REPO + "/releases/download/") or (digest and not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise SystemExit(f"Unexpected release data: {url} {digest}")
            e = self.signature(version, a)
            tested = self.platforms["tested"].get(version, {}).get(end) or e.get("tested") or "No record"
            rows.append({"name": name, "file": a["name"], "url": url, "sha256": digest, "size": f'{a["size"] / 1024 / 1024:.1f} MB', "signature": x["modes"][e["signing"]["mode"] if e else ""],
                         "tested": x["tests"].get(tested, tested), "proven": tested not in ("No record", "Not tested")})
        return rows

    def downloads(self, lang):
        x, new, shown = self.text[lang], [f for f in self.platforms["files"] if f[0] != "windows.zip"], []
        if not any(r["tag_name"].startswith("v2") for r in self.releases):
            shown.append({"title": "TUFU DB Tools 2", "rows": self.rows(lang, "2", [], new)})
        for r in self.releases[:4]:
            version = r["tag_name"].removeprefix("v")
            shown.append({"title": r["name"] or version, "kind": x["pre"] if r["prerelease"] else x["stable"], "date": (r["published_at"] or "")[:10], "url": r["html_url"],
                          "rows": self.rows(lang, version, r["assets"], [f for f in self.platforms["files"] if (f[0] == "windows.zip") == version.startswith("1.")])})
        self.page(lang, "downloads.html", "downloads", "Downloads", x["downloads_title"], releases=shown)

    def changelog(self, lang):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n", 1)[1]
        text = re.sub(r"\[([^\]]+)\]\((?!https://)[^)]+\)", r"\1", text)       # links to files of the repository
        self.page(lang, "changelog.html", "changelog", "Article", self.text[lang]["changelog_title"], html=guide.render(text, self.style("en", lang)), htmlLang="en")

    def build(self):
        bad = guide.problems()
        if bad:
            raise SystemExit("\n".join(bad))
        self.put("icon.png", (ROOT / "assets" / "image" / "TUFU-DB-Tools-64.png").read_bytes())
        for f in sorted((guide.folder() / "images").glob("*.jpg")):
            self.put(f"images/{f.name}", f.read_bytes())
        for lang in ("en", "km"):
            self.start(lang), self.docs(lang), self.downloads(lang), self.changelog(lang)
            for key in ("installation", "tutorials", "about", "privacy"):
                self.text_page(lang, key)
        self.page("en", "404.html", "", "Lost", self.text["en"]["lost"])
        self.put("site.json", json.dumps({"url": self.url, "base": self.base, "repo": REPO, "text": {k: {a: b for a, b in v.items() if a not in self.LISTS} for k, v in self.text.items()},
                                          "pages": self.pages}, ensure_ascii=False, indent=1) + "\n")


def read_pages(folder: Path) -> dict:
    return {n: p.read_bytes() for n, p in files_of(folder).items()}


def check(data: dict, url: str) -> list:
    """data: {name: content}. Every link and picture of the finished pages must exist, with its anchor."""
    read = {n: c.decode("utf-8") for n, c in sorted(data.items()) if n.endswith(".html")}
    bad, ids, prefix = [], {}, urlsplit(url).path
    for p, text in read.items():
        ids[p] = set(re.findall(r'\bid="([^"]+)"', text))
        if len(re.findall(r"<h1\b", text)) != 1:
            bad.append(f"{p}: needs exactly one h1")
        for m in re.findall(r"<img\b[^>]*>", text):
            if " alt=" not in m:
                bad.append(f"{p}: a picture has no text")
    for p, text in read.items():
        for target in set(re.findall(r'(?:href|src)="([^"]+)"', text)):
            u = urlsplit(html.unescape(target))
            if u.scheme:
                if u.scheme != "https":
                    bad.append(f"{p}: {target}")
                continue
            path = unquote(u.path)
            if path.startswith("/"):
                f = path[len(prefix):] if path.startswith(prefix) else path
            else:
                f = posixpath.normpath(posixpath.join(posixpath.dirname(p), path)) if path else p
            if f not in data:
                bad.append(f"{p}: {target} does not exist")
            elif u.fragment and u.fragment not in ids.get(f, ()):
                bad.append(f"{p}: {target} has no such part")
    return bad


def check_pages(data: dict, site: Site) -> list:
    """The finished pages: all there, links right, nothing from other servers, no code inside the pages."""
    bad = check(data, site.url)
    wanted = {("km/" if p["lang"] == "km" else "") + p["path"] for p in site.pages}
    have = {n for n in data if n.endswith(".html")}
    bad += [f"missing: {n}" for n in sorted(wanted - have)] + [f"unknown page: {n}" for n in sorted(have - wanted)]
    kinds = {Path(n).suffix for n in data} - {".html", ".css", ".js", ".json", ".jpg", ".png", ".xml", ".txt"}
    bad += [f"does not belong into the website: *{k}" for k in sorted(kinds)]
    for n in sorted(have):
        text = data[n].decode("utf-8")
        shell = re.sub(r'<script type="application/json"[^>]*>.*?</script>', "", text, flags=re.S)
        if "default-src 'self'" not in text or re.search(r'<script(?![^>]* src="[^":]+")|<[^>]+\son\w+="|<[^>]+\sstyle="|<[^>]+\ssrc="https?:|<link[^>]+stylesheet[^>]+href="https?:', shell):
            bad.append(f"{n}: code in the page, or something from another server")
        if f'<html lang="{"km" if n.startswith("km/") else "en"}">' not in text or f'<link rel="canonical" href="{site.url}{n}">' not in text:
            bad.append(f"{n}: wrong language or address")
    for n, text in data.items():
        if n.endswith(".css") and re.search(rb"url\((?!data:)|@import", text):
            bad.append(f"{n}: loads something")
    return bad


def files_of(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()} if folder.is_dir() else {}


def list_of(out: Path) -> Path:
    """The names of the files that this script made. Beside the folder, so it is not published."""
    return out.with_name(out.name + ".files.txt")


def owned(out: Path) -> set:
    f = list_of(out)
    names = set(f.read_text(encoding="utf-8").split("\n")) - {""} if f.is_file() else set()
    if any(n.startswith("/") or ".." in n.split("/") or ":" in n or "\\" in n for n in names):
        raise SystemExit(f"{f} was changed: it has names outside the folder.")
    return names


def differences(a: dict, out: Path) -> list:
    b = files_of(out)
    return sorted([f"missing: {n}" for n in a.keys() - b.keys()] + [f"not made by this script, but it does not belong there: {n}" for n in b.keys() - a.keys()]
                  + [f"old: {n}" for n in a.keys() & b.keys() if a[n] != b[n].read_bytes()] + ([] if owned(out) == set(a) else [f"old: {list_of(out).name}"]))


def update(a: dict, out: Path) -> int:
    """Put the content into the folder. Returns how many files changed."""
    b, mine, changed = files_of(out), owned(out), 0
    foreign = [n for n in a if n in b and n not in mine and a[n] != b[n].read_bytes()]
    if foreign:
        raise SystemExit(f"{out} has other files with these names, nothing was changed: {', '.join(foreign[:5])}")
    for n in a:
        if n not in b or a[n] != b[n].read_bytes():
            (out / n).parent.mkdir(parents=True, exist_ok=True)
            (out / n).write_bytes(a[n])
            changed += 1
    for n in (mine - set(a)) & set(b):
        b[n].unlink()
        changed += 1
    list_of(out).write_text("\n".join(sorted(a)) + "\n", encoding="utf-8", newline="\n")
    return changed


def trim(releases: list) -> list:
    """Only what the page needs, and only published releases: a draft is nobody's business."""
    return [{**{k: r[k] for k in ("tag_name", "name", "draft", "prerelease", "published_at", "html_url")},
             "assets": [{k: a.get(k) for k in ("name", "size", "digest", "browser_download_url")} for a in r["assets"]]} for r in releases if not r["draft"]]


def ask_github():
    """Reads public pages of GitHub only. No token is needed."""
    def get(url):
        if not url.startswith((API, REPO + "/releases/download/")):
            raise SystemExit(f"Unexpected address: {url}")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "build-site"}), timeout=30) as f:
            return f.read(4 << 20)
    releases = trim(json.loads(get(API)))
    for r in releases:
        a = next((a for a in r["assets"] if a["name"] == "release-metadata.json"), None)
        if a:
            data = get(a["browser_download_url"])
            if a["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
                raise SystemExit(f"release-metadata.json of {r['tag_name']}: wrong checksum")
            if not re.fullmatch(r"v[0-9A-Za-z.-]+", r["tag_name"]):
                raise SystemExit(f"Unexpected tag: {r['tag_name']}")
            json.loads(data)
            (SITE / "metadata" / f"{r['tag_name']}.json").write_bytes(data)
    (SITE / "releases.json").write_text(json.dumps(releases, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(releases)} published releases on GitHub")


def main():
    a = argparse.ArgumentParser(description="Content of the website. Nothing is uploaded.")
    a.add_argument("--out", type=Path, default=OUT)
    a.add_argument("--check", action="store_true", help="change nothing, fail when the folder is not up to date")
    a.add_argument("--check-pages", type=Path, metavar="DIR", help="check the finished pages in this folder")
    a.add_argument("--update-releases", action="store_true", help="ask GitHub for the published releases first")
    a.add_argument("--url", default="", help="address of the website, when it is not the one in website/platforms.json")
    a = a.parse_args()
    if a.update_releases:
        ask_github()
    if a.out.is_dir() and any(a.out.iterdir()) and not list_of(a.out).is_file():
        raise SystemExit(f"{a.out} is not empty and was not made by this script.")
    releases = json.loads((SITE / "releases.json").read_text(encoding="utf-8"))
    metadata = {f.stem.removeprefix("v"): json.loads(f.read_text(encoding="utf-8")) for f in (SITE / "metadata").glob("v*.json")}
    site = Site(releases, metadata, a.url)
    site.build()
    if a.check_pages:
        bad = check_pages(read_pages(a.check_pages), site)
        print("\n".join(bad[:60]) if bad else f"{len(site.pages)} pages, all links work.")
        return 1 if bad else 0
    if a.check:
        bad = differences(site.data, a.out)
        print("\n".join(bad[:40] + ["Run: python scripts/build-site.py"]) if bad else f"{a.out} is up to date: {len(site.pages)} pages.")
        return 1 if bad else 0
    print(f"{len(site.pages)} pages. {update(site.data, a.out)} files changed in {a.out}. Now: npm run build, in web. Nothing was uploaded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
