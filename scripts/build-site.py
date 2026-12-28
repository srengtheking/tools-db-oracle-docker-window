"""
Build the website into web/public, the folder that Vercel publishes:

  python scripts/build-site.py                    make it again after a change of a text, a picture or the style
  python scripts/build-site.py --check            only say whether web/public is up to date (CI does this)
  python scripts/build-site.py --update-releases  first ask GitHub which releases are published

The texts come from guide/ (the same files as in the program), website/ and CHANGELOG.md. Only the standard library is used.
Everything is built and checked in a temporary folder first. Then only files that this script made before are replaced or
removed: web/public.files.txt is the list of them. Other files are never touched. Nothing is uploaded.

Downloads: website/releases.json is what GitHub said. How a file is signed comes from the release-metadata.json of that
release (website/metadata), and only when its SHA-256 is the one of the published file.
"""

import argparse
import hashlib
import html
import json
import posixpath
import re
import shutil
import struct
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services import guide  # noqa: E402

SITE = ROOT / "website"
REPO = "https://github.com/srengtheking/tools-db-oracle-docker-window"
API = "https://api.github.com/repos/srengtheking/tools-db-oracle-docker-window/releases"
PAGES = ("index", "features", "docs", "installation", "tutorials", "downloads", "changelog", "about")
OUT = ROOT / "web" / "public"
THEME_ICON = '<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10 3a7 7 0 0 1 0 14z" fill="currentColor"/></svg>'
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


def picture(base, src, alt, enlarge, lazy=True):
    """A link to the picture, so it can be opened without JavaScript too. site.js shows it in a window."""
    w, h = size_of(guide.folder() / "images" / src)
    return (f'<figure><a class="shot" href="{base}images/{esc(src)}" title="{esc(enlarge)}"><img src="{base}images/{esc(src)}" alt="{alt}" width="{w}" height="{h}"{" loading=lazy" if lazy else ""}></a>'
            f'<figcaption>{alt}</figcaption></figure>')


class WebStyle(guide.Style):
    """base: the way up to the top folder. docs: the way to the topics."""

    def __init__(self, lang, base, docs, text):
        super().__init__(lang)
        self.base, self.docs, self.text = base, docs, text

    def link(self, target, text):
        if target.startswith("https://"):
            return f'<a href="{esc(target)}" rel="noopener">{text}</a>'
        topic, _, anchor = target.partition("#")
        return f'<a href="{self.docs}{topic}.html{"#" + anchor if anchor else ""}">{text}</a>'

    def image(self, src, alt):
        return picture(self.base, src, alt, self.text["enlarge"])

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
    def __init__(self, out: Path, releases, metadata=None, url=""):
        """metadata: {version: the release-metadata.json of that release}"""
        self.out, self.releases, self.metadata = out, [r for r in releases or [] if not r["draft"]], metadata or {}
        self.text = json.loads((SITE / "text.json").read_text(encoding="utf-8"))
        self.platforms = json.loads((SITE / "platforms.json").read_text(encoding="utf-8"))
        self.url = url or self.platforms["url"]
        self.data = {}       # {name: content} of everything that was written

    def put(self, name, content):
        content = content.encode("utf-8") if isinstance(content, str) else content
        f = self.out / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(content)
        self.data[name] = content

    def write(self, lang, path, key, title, body, wide=True, summary=""):
        """path: from the folder of the language."""
        x, folder = self.text[lang], "" if lang == "en" else "km/"
        base = "../" * (folder + path).count("/")
        here = base + folder
        other = base + ("km/" if lang == "en" else "") + path
        links = "".join(f'<a href="{here}{"docs/index" if k == "docs" else k}.html"{" aria-current=page" if k == key else ""}>{esc(x["nav"][k])}</a>' for k in PAGES)
        summary = summary or x["description"]
        page = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>{esc(title)}{"" if key == "index" else " – TUFU DB Tools"}</title>
<meta name="description" content="{esc(summary)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(summary)}">
<meta property="og:image" content="{self.url}images/dashboard.jpg">
<link rel="canonical" href="{self.url}{folder}{path}">
<link rel="alternate" hreflang="en" href="{self.url}{path}">
<link rel="alternate" hreflang="km" href="{self.url}km/{path}">
<link rel="icon" href="{base}icon.png">
<script src="{base}theme.js"></script>
<link rel="stylesheet" href="{base}style.css">
<script src="{base}site.js" defer></script>
</head>
<body data-base="{base or './'}" data-lang="{folder}" data-copy="{esc(x['copy'])}" data-copied="{esc(x['copied'])}" data-close="{esc(x['close'])}">
<a class="skip" href="#main">{esc(x['skip'])}</a>
<header class="top"><div class="bar">
<a class="brand" href="{here}index.html"><img src="{base}icon.png" width="32" height="32" alt="">TUFU DB Tools</a>
<button class="tool" type="button" data-act="menu" aria-expanded="false" aria-controls="nav">{esc(x['menu'])}</button>
<nav id="nav">{links}<a href="{REPO}" rel="noopener">GitHub</a></nav>
<button class="tool" type="button" data-act="search">{esc(x['search'])}<kbd>/</kbd></button>
<button class="tool" type="button" data-act="theme" title="{esc(x['theme'])}" aria-label="{esc(x['theme'])}">{THEME_ICON}</button>
<a class="tool" href="{other}" lang="{'km' if lang == 'en' else 'en'}" hreflang="{'km' if lang == 'en' else 'en'}">{esc(x['language'])}</a>
</div></header>
<main id="main" class="page{'' if wide else ' narrow'}">
{body}
</main>
<footer><div><p>{esc(x['foot'])}</p><p><a href="{here}about.html">{esc(x['nav']['about'])}</a> <a href="{here}privacy.html">{esc(x['privacy'])}</a> <a href="{REPO}" rel="noopener">GitHub</a></p></div></footer>
<dialog id="search" aria-label="{esc(x['search'])}"><form method="dialog"><input type="search" placeholder="{esc(x['search_hint'])}" aria-label="{esc(x['search'])}"><button class="tool" type="button" data-act="close">{esc(x['close'])}</button></form><p hidden>{esc(x['nothing'])}</p><ul></ul></dialog>
</body>
</html>
"""
        self.put(folder + path, page)

    # ---- pages
    def rows(self, lang, features, first=0):
        x, base = self.text[lang], "" if lang == "en" else "../"
        return "".join(f'<section class="row"><div><h2>{esc(name)}</h2><p>{esc(text)}</p><p><a href="docs/{topic}.html">{esc(x["guide"])}: {esc(guide.library(lang)[topic].title)}</a></p></div>'
                       + picture(base, f"{image}.jpg", esc(name), x["enlarge"]) + "</section>" for image, name, text, topic in features)

    def latest(self, lang):
        """One line about what can really be downloaded now."""
        x = self.text[lang]
        if not self.releases:
            return esc(x["unpublished"])
        r = self.releases[0]
        line = f'{esc(x["latest"])}: <a href="downloads.html">{esc(r["tag_name"])}</a> ({esc((r["published_at"] or "")[:10])})'
        return line + ("" if any(v["tag_name"].startswith("v2") for v in self.releases) else f'. {esc(x["unpublished"])}')

    def home(self, lang):
        x, base = self.text[lang], "" if lang == "en" else "../"
        ways = "".join(f'<li><a href="docs/{k}.html"><strong>{esc(a)}</strong><span>{esc(b)}</span></a></li>' for k, a, b in x["ways"])
        systems = "".join(f'<li><strong>{esc(a)}</strong><span>{esc(b)}</span></li>' for a, b in x["systems"])
        best = [f for f in x["features"] if f[0] in ("create", "sql", "backup")]
        self.write(lang, "index.html", "index", "TUFU DB Tools – " + x["headline"].rstrip(".។"), f"""<section class="hero"><div class="say"><h1 lang="{lang}">{esc(x['headline'])}</h1><p class="lead">{esc(x['description'])}</p>
<div class="go"><a class="button main" href="downloads.html">{esc(x['get'])}</a><a class="button" href="docs/index.html">{esc(x['read'])}</a></div><p class="small">{self.latest(lang)}</p></div>
{picture(base, "dashboard.jpg", esc(x["shot"]), x["enlarge"], False)}</section>
<h2 class="quiet">{esc(x['runs'])}</h2><ul class="systems">{systems}</ul>
{self.rows(lang, best)}
<p class="allof"><a class="button" href="features.html">{esc(x['all_features'])}</a></p>
<h2>{esc(x['careful'])}</h2><ul class="care">{''.join(f'<li>{esc(c)}</li>' for c in x['care'])}</ul>
<h2>{esc(x['topics'])}</h2><ul class="ways">{ways}</ul>""")

    def features(self, lang):
        x = self.text[lang]
        more = "".join(f'<li><a href="docs/{k}.html"><strong>{esc(a)}</strong><span>{esc(b)}</span></a></li>' for a, b, k in x["more"])
        self.write(lang, "features.html", "features", x["features_title"], f"""<h1>{esc(x['features_title'])}</h1><p class="lead">{esc(x['features_lead'])}</p>{self.rows(lang, x['features'])}
<h2>{esc(x['also'])}</h2><ul class="ways">{more}</ul>
<h2>{esc(x['limits'])}</h2><ul class="care">{''.join(f'<li>{esc(c)}</li>' for c in x['cannot'])}</ul>""")

    def page(self, lang, key):
        text = (SITE / "pages" / lang / f"{key}.md").read_text(encoding="utf-8")
        title = re.match(r"# (.+)", text).group(1)
        for target in re.findall(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)", text):
            if not target.startswith("https://") and target not in guide.library(lang).topics:
                raise SystemExit(f"website/pages/{lang}/{key}.md: no topic '{target}'")
        self.write(lang, f"{key}.html", key, title, f'<article>{guide.render(text, WebStyle(lang, "" if lang == "en" else "../", "docs/", self.text[lang]))}</article>', False)

    def docs(self, lang):
        x, lib = self.text[lang], guide.library(lang)
        up = "../" if lang == "en" else "../../"

        def side(now=""):
            return "".join(f'<details{" open" if not now or lib[now].category == key else ""}><summary>{esc(name)}</summary><ul>'
                           + "".join(f'<li><a href="{t.id}.html"{" aria-current=page" if t.id == now else ""}>{esc(t.title)}</a></li>' for t in topics) + "</ul></details>" for key, name, topics in lib.categories())
        cards = "".join(f'<h2>{esc(name)}</h2><ul class="ways">' + "".join(f'<li><a href="{t.id}.html"><strong>{esc(t.title)}</strong><span>{esc(t.summary)}</span></a></li>' for t in topics) + "</ul>" for _, name, topics in lib.categories())
        self.write(lang, "docs/index.html", "docs", x["docs_title"], f'<h1>{esc(x["docs_title"])}</h1><p class="lead">{esc(x["docs_lead"])}</p>{cards}')
        for t in lib.topics.values():
            body = guide.render(t.body, WebStyle(t.lang, up, "", x))
            before, after = lib.beside(t.id)
            pick = (f'<div class="ospick"><span>{esc(x["system"])}</span>' + "".join(f'<button type="button" data-os-pick="{k}" aria-pressed="false">{esc(n)}</button>' for k, n in (("windows", "Windows"), ("macos", "macOS"), ("all", x["all"])))
                    + "</div>") if 'class="os ' in body else ""
            toc = "".join(f'<li><a href="#{a}">{esc(n)}</a></li>' for a, n in t.headings)
            rel = "".join(f'<li><a href="{k}.html">{esc(lib[k].title)}</a></li>' for k in t.related)
            steps = "".join(f'<a href="{n.id}.html"><small>{esc(x[k])}</small>{esc(n.title)}</a>' for k, n in (("previous", before), ("next", after)) if n)
            old = f'<div class="note"><p>{esc(x["untranslated"])}</p></div>' if t.lang != lang else ""
            self.write(lang, f"docs/{t.id}.html", "docs", t.title, f"""<div class="docs"><nav class="side" id="side" aria-label="{esc(x['docs_title'])}">{side(t.id)}</nav>
<article><button class="tool sidetoggle" type="button" data-act="side" aria-controls="side" aria-expanded="true">{esc(x['topic_list'])}</button><p class="crumbs"><a href="index.html">{esc(x['docs_title'])}</a> › {esc(lib.category(t.category))}</p><h1>{esc(t.title)}</h1><p class="lead">{esc(t.summary)}</p>{old}{pick}<div lang="{t.lang}">{body}</div><div class="beside">{steps}</div></article>
<aside class="toc">{f'<h2>{esc(x["toc"])}</h2><ul>{toc}</ul>' if toc else ''}{f'<h2>{esc(x["related"])}</h2><ul>{rel}</ul>' if rel else ''}</aside></div>""", summary=t.summary)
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

    def table(self, lang, version, assets, wanted):
        x, rows = self.text[lang], ""
        cell = lambda key, inner, cls="": f'<td data-name="{esc(x[key])}"{f" class={cls}" if cls else ""}>{inner}</td>'
        for end, name in wanted:
            a = next((a for a in assets if a["name"] in (f"TUFU-DB-Tools-{version}-{end}", f"TUFU-DB-Tools-v{version}-{end}")), None)
            if not a:                                    # each file for itself: an EXE does not stand in for a missing MSI
                rows += f'<tr class="absent">{cell("file", esc(name))}<td colspan="3">{esc(x["missing"])}</td></tr>'
                continue
            url, digest = a["browser_download_url"], (a.get("digest") or "").removeprefix("sha256:")
            if not url.startswith(REPO + "/releases/download/") or (digest and not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise SystemExit(f"Unexpected release data: {url} {digest}")
            e = self.signature(version, a)
            tested = self.platforms["tested"].get(version, {}).get(end) or e.get("tested") or "No record"
            rows += (f'<tr>{cell("file", f"""<strong>{esc(name)}</strong><a href="{esc(url)}" rel="noopener">{esc(a["name"])}</a><code class="hash">{digest or esc(x["no_state"])}</code>""")}'
                     + cell("size", f'{a["size"] / 1024 / 1024:.1f} MB') + cell("signature", esc(x["modes"][e["signing"]["mode"] if e else ""]))
                     + cell("tested", esc(x["tests"].get(tested, tested)), "untested" if tested in ("No record", "Not tested") else "") + "</tr>")
        return (f'<div class="table"><table class="files"><thead><tr><th>{esc(x["file"])}, {esc(x["checksum"])}</th><th>{esc(x["size"])}</th><th>{esc(x["signature"])}</th><th>{esc(x["tested"])}</th></tr></thead>'
                f'<tbody>{rows}</tbody></table></div>')

    def downloads(self, lang):
        x, body = self.text[lang], ""
        new = [f for f in self.platforms["files"] if f[0] != "windows.zip"]
        if not any(r["tag_name"].startswith("v2") for r in self.releases):
            body += f'<section class="release"><h2>TUFU DB Tools 2</h2><p>{esc(x["unpublished"])}.</p>{self.table(lang, "2", [], new)}</section>'
        for r in self.releases[:4]:
            version = r["tag_name"].removeprefix("v")
            old = version.startswith("1.")
            body += (f'<section class="release"><h2>{esc(r["name"] or version)} <span class="tag">{esc(x["pre"] if r["prerelease"] else x["stable"])}</span></h2><p>{esc((r["published_at"] or "")[:10])} <a href="{esc(r["html_url"])}" rel="noopener">{esc(x["notes"])}</a></p>'
                     + self.table(lang, version, r["assets"], [f for f in self.platforms["files"] if (f[0] == "windows.zip") == old]) + "</section>")
        self.write(lang, "downloads.html", "downloads", x["downloads_title"],
                   f'<h1>{esc(x["downloads_title"])}</h1><p class="lead">{esc(x["downloads_lead"])}</p><div class="note warning"><p>{esc(x["warn"])} <a href="docs/signatures.html">{esc(x["check"])}</a></p></div>{body}'
                   f'<p><a class="button" href="{REPO}/releases" rel="noopener">GitHub Releases</a></p>')

    def changelog(self, lang):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n", 1)[1]
        text = re.sub(r"\[([^\]]+)\]\((?!https://)[^)]+\)", r"\1", text)       # links to files of the repository
        x = self.text[lang]
        self.write(lang, "changelog.html", "changelog", x["changelog_title"], f'<article lang="en"><h1 lang="{lang}">{esc(x["changelog_title"])}</h1>{guide.render(text, WebStyle("en", "", "docs/", x))}</article>', False)

    def build(self):
        bad = guide.problems()
        if bad:
            raise SystemExit("\n".join(bad))
        for name in ("style.css", "site.js", "theme.js"):
            self.put(name, (SITE / name).read_text(encoding="utf-8"))
        self.put("icon.png", (ROOT / "assets" / "image" / "TUFU-DB-Tools-64.png").read_bytes())
        for f in sorted((guide.folder() / "images").glob("*.jpg")):
            self.put(f"images/{f.name}", f.read_bytes())
        for lang in ("en", "km"):
            self.home(lang), self.features(lang), self.docs(lang), self.downloads(lang), self.changelog(lang)
            for key in ("installation", "tutorials", "about", "privacy"):
                self.page(lang, key)
        x = self.text["en"]
        # The address of a missing page can have any depth, so this one page needs full paths
        self.write("en", "404.html", "", x["lost"], f'<h1>{esc(x["lost"])}</h1><p><a class="button main" href="index.html">{esc(x["home"])}</a></p>', False)
        top = urlsplit(self.url).path
        lost = self.data["404.html"].decode("utf-8").replace("km/404.html", "km/index.html")
        self.put("404.html", re.sub(r'(href|src)="(?!https?:|#|/)([^"]+)"', lambda m: f'{m.group(1)}="{top}{m.group(2)}"', lost).replace('data-base="./"', f'data-base="{top}"'))
        self.put("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                 + "".join(f"<url><loc>{self.url}{p}</loc></url>\n" for p in self.pages if p != "404.html") + "</urlset>\n")
        self.put("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {self.url}sitemap.xml\n")

    @property
    def pages(self):
        return [n for n in self.data if n.endswith(".html")]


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
    return sorted([f"missing: {n}" for n in a.keys() - b.keys()] + [f"not made by this script, but it would be published: {n}" for n in b.keys() - a.keys()]
                  + [f"old: {n}" for n in a.keys() & b.keys() if a[n] != b[n].read_bytes()] + ([] if owned(out) == set(a) else [f"old: {list_of(out).name}"]))


def update(a: dict, new: Path, out: Path) -> int:
    """Put the finished pages into the folder. Returns how many files changed."""
    b, mine, changed = files_of(out), owned(out), 0
    foreign = [n for n in a if n in b and n not in mine and a[n] != b[n].read_bytes()]
    if foreign:
        raise SystemExit(f"{out} has other files with these names, nothing was changed: {', '.join(foreign[:5])}")
    for n in a:
        if n not in b or a[n] != b[n].read_bytes():
            (out / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(new / n, out / n)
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
    a = argparse.ArgumentParser(description="Build the website. Nothing is uploaded.")
    a.add_argument("--out", type=Path, default=OUT)
    a.add_argument("--check", action="store_true", help="change nothing, fail when the folder is not up to date")
    a.add_argument("--update-releases", action="store_true", help="ask GitHub for the published releases first")
    a.add_argument("--url", default="", help="address of the website, when it is not the one in website/platforms.json")
    a = a.parse_args()
    if a.update_releases:
        ask_github()
    if a.out.is_dir() and any(a.out.iterdir()) and not list_of(a.out).is_file():
        raise SystemExit(f"{a.out} is not empty and was not made by this script.")
    releases = json.loads((SITE / "releases.json").read_text(encoding="utf-8"))
    metadata = {f.stem.removeprefix("v"): json.loads(f.read_text(encoding="utf-8")) for f in (SITE / "metadata").glob("v*.json")}
    with tempfile.TemporaryDirectory(prefix="tufu-site-") as t:
        new = Path(t) / "site"
        new.mkdir()
        site = Site(new, releases, metadata, a.url)
        site.build()
        bad = check(site.data, site.url)
        if bad:
            print("\n".join(bad))
            return 1
        if a.check:
            bad = differences(site.data, a.out)
            print("\n".join(bad[:40] + ["Run: python scripts/build-site.py"]) if bad else f"{a.out} is up to date: {len(site.pages)} pages, all links work.")
            return 1 if bad else 0
        print(f"{len(site.pages)} pages, all links work. {update(site.data, new, a.out)} files changed in {a.out}. Nothing was uploaded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
