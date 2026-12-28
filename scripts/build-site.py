"""
Build the documentation website: python scripts/build-site.py [--out FOLDER] [--releases FILE]

The texts come from guide/ (the same files as in the program), website/ and CHANGELOG.md. Only the standard library is used.
--releases is the answer of https://api.github.com/repos/<repository>/releases, so the Downloads page lists only files that
exist. The build fails when a link, picture or checksum is wrong.
"""

import argparse
import html
import json
import re
import shutil
import struct
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services import guide  # noqa: E402

SITE = ROOT / "website"
REPO = "https://github.com/srengtheking/tools-db-oracle-docker-window"
URL = "https://srengtheking.github.io/tools-db-oracle-docker-window/"
PAGES = ("index", "features", "docs", "installation", "tutorials", "downloads", "changelog")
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
        w, h = size_of(guide.folder() / "images" / src)
        return f'<figure><img src="{self.base}images/{esc(src)}" alt="{alt}" width="{w}" height="{h}" loading="lazy"><figcaption>{alt}</figcaption></figure>'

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
    def __init__(self, out: Path, releases):
        self.out, self.releases = out, releases
        self.text = json.loads((SITE / "text.json").read_text(encoding="utf-8"))
        self.platforms = json.loads((SITE / "platforms.json").read_text(encoding="utf-8"))
        self.made = []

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
<meta property="og:image" content="{URL}images/dashboard.jpg">
<link rel="canonical" href="{URL}{folder}{path}">
<link rel="alternate" hreflang="en" href="{URL}{path}">
<link rel="alternate" hreflang="km" href="{URL}km/{path}">
<link rel="icon" href="{base}icon.png">
<script src="{base}theme.js"></script>
<link rel="stylesheet" href="{base}style.css">
<script src="{base}site.js" defer></script>
</head>
<body data-base="{base or './'}" data-lang="{folder}" data-copy="{esc(x['copy'])}" data-copied="{esc(x['copied'])}">
<a class="skip" href="#main">{esc(x['skip'])}</a>
<header class="top"><div class="bar">
<a class="brand" href="{here}index.html"><img src="{base}icon.png" width="32" height="32" alt="">TUFU DB Tools</a>
<button class="tool" type="button" data-act="menu" aria-expanded="false" aria-controls="nav">{esc(x['menu'])}</button>
<nav id="nav">{links}<a href="{REPO}" rel="noopener">GitHub</a></nav>
<button class="tool" type="button" data-act="search">{esc(x['search'])}<kbd>/</kbd></button>
<button class="tool" type="button" data-act="theme">{esc(x['theme'])}</button>
<a class="tool" href="{other}" lang="{'km' if lang == 'en' else 'en'}" hreflang="{'km' if lang == 'en' else 'en'}">{esc(x['language'])}</a>
</div></header>
<main id="main" class="page{'' if wide else ' narrow'}">
{body}
</main>
<footer><div>{esc(x['foot'])}</div></footer>
<dialog id="search" aria-label="{esc(x['search'])}"><form method="dialog"><input type="search" placeholder="{esc(x['search_hint'])}" aria-label="{esc(x['search'])}"><button class="tool" type="button" data-act="close">{esc(x['close'])}</button></form><p hidden>{esc(x['nothing'])}</p><ul></ul></dialog>
</body>
</html>
"""
        f = self.out / folder / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(page, encoding="utf-8", newline="\n")
        self.made.append(f)

    # ---- pages
    def home(self, lang):
        x = self.text[lang]
        base = "" if lang == "en" else "../"
        w, h = size_of(guide.folder() / "images" / "dashboard.jpg")
        ways = "".join(f'<li><a href="docs/{k}.html"><strong>{esc(a)}</strong><span>{esc(b)}</span></a></li>' for k, a, b in x["ways"])
        self.write(lang, "index.html", "index", "TUFU DB Tools – " + x["headline"].rstrip(".។"), f"""<section class="hero"><div><h1 lang="{lang}">{esc(x['headline'])}</h1><p class="lead">{esc(x['description'])}</p>
<div class="go"><a class="button main" href="downloads.html">{esc(x['get'])}</a><a class="button" href="docs/index.html">{esc(x['read'])}</a></div><small>{esc(x['facts'])}</small></div>
<figure><img src="{base}images/dashboard.jpg" alt="{esc(x['shot'])}" width="{w}" height="{h}"><figcaption>{esc(x['shot'])}</figcaption></figure></section>
<h2>{esc(x['topics'])}</h2><ul class="ways">{ways}</ul>
<h2>{esc(x['careful'])}</h2><ul class="care">{''.join(f'<li>{esc(c)}</li>' for c in x['care'])}</ul>""")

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
            self.write(lang, f"docs/{t.id}.html", "docs", t.title, f"""<div class="docs"><nav class="side" aria-label="{esc(x['docs_title'])}">{side(t.id)}</nav>
<article><p class="crumbs"><a href="index.html">{esc(x['docs_title'])}</a> › {esc(lib.category(t.category))}</p><h1>{esc(t.title)}</h1><p class="lead">{esc(t.summary)}</p>{old}{pick}<div lang="{t.lang}">{body}</div><div class="beside">{steps}</div></article>
<aside class="toc">{f'<h2>{esc(x["toc"])}</h2><ul>{toc}</ul>' if toc else ''}{f'<h2>{esc(x["related"])}</h2><ul>{rel}</ul>' if rel else ''}</aside></div>""", summary=t.summary)
        index = [{"id": t.id, "title": t.title, "url": f"docs/{t.id}.html", "keys": f"{t.keywords} {t.summary}", "text": guide.text_of(t)} for t in lib.topics.values()]
        (self.out / ("" if lang == "en" else "km") / "search.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    def downloads(self, lang):
        x, body = self.text[lang], ""
        for r in [r for r in self.releases or [] if not r["draft"]][:4]:
            version = r["tag_name"].lstrip("v")
            state = self.platforms["versions"].get(version, {})
            rows, seen = "", set()
            for end, name, system in self.platforms["files"]:
                a = next((a for a in r["assets"] if a["name"].endswith(end)), None)
                if not a:
                    continue
                seen.add(system)
                url, digest = a["browser_download_url"], (a.get("digest") or "").removeprefix("sha256:")
                if not url.startswith(REPO + "/releases/download/") or (digest and not re.fullmatch(r"[0-9a-f]{64}", digest)):
                    raise SystemExit(f"Unexpected release data: {url} {digest}")
                s = state.get(system, {})
                rows += (f'<tr><td data-name="{esc(x["file"])}"><a href="{esc(url)}" rel="noopener">{esc(a["name"])}</a><br><code class="hash">{digest or esc(x["no_state"])}</code></td><td data-name="{esc(x["system_"])}">{esc(name)}</td>'
                         f'<td data-name="{esc(x["size"])}">{a["size"] / 1024 / 1024:.1f} MB</td><td data-name="{esc(x["signature"])}">{esc(s.get("signed", x["no_state"]))}</td>'
                         f'<td data-name="{esc(x["tested"])}"{"" if s.get("tested") and not s["tested"].startswith("Not") else " class=untested"}>{esc(s.get("tested", x["no_state"]))}</td></tr>')
            body += (f'<section class="release"><h2>{esc(r["name"] or version)} <span class="tag">{esc(x["pre"] if r["prerelease"] else x["stable"])}</span></h2><p>{esc((r["published_at"] or "")[:10])} · <a href="{esc(r["html_url"])}" rel="noopener">{esc(x["notes"])}</a></p>'
                     f'<div class="table"><table class="files"><thead><tr><th>{esc(x["file"])}, {esc(x["checksum"])}</th><th>{esc(x["system_"])}</th><th>{esc(x["size"])}</th><th>{esc(x["signature"])}</th><th>{esc(x["tested"])}</th></tr></thead><tbody>{rows}</tbody></table></div></section>')
            missing = [n for _, n, s in self.platforms["files"][:5] if s not in seen]
            if missing and version[:1] != "1":
                body += f'<p class="lead">{esc(x["missing"])}: {esc(", ".join(missing))}</p>'
        body = body or f'<div class="note"><p>{esc(x["none"])}</p></div><p><a class="button main" href="{REPO}/releases" rel="noopener">GitHub Releases</a></p>'
        self.write(lang, "downloads.html", "downloads", x["downloads_title"], f'<h1>{esc(x["downloads_title"])}</h1><p class="lead">{esc(x["downloads_lead"])} <a href="docs/signatures.html">{esc(x["check"])}</a></p>{body}')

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
            shutil.copyfile(SITE / name, self.out / name)
        shutil.copyfile(ROOT / "assets" / "image" / "TUFU-DB-Tools-64.png", self.out / "icon.png")
        shutil.copytree(guide.folder() / "images", self.out / "images")
        (self.out / ".nojekyll").write_text("")
        for lang in ("en", "km"):
            self.home(lang), self.docs(lang), self.downloads(lang), self.changelog(lang)
            for key in ("features", "installation", "tutorials"):
                self.page(lang, key)
        x = self.text["en"]
        # The address of a missing page can have any depth, so this one page needs full paths
        self.write("en", "404.html", "", x["lost"], f'<h1>{esc(x["lost"])}</h1><p><a class="button main" href="index.html">{esc(x["home"])}</a></p>', False)
        f = self.out / "404.html"
        f.write_text(re.sub(r'(href|src)="(?!https?:|#|/)([^"]+)"', lambda m: f'{m.group(1)}="{urlsplit(URL).path}{m.group(2)}"', f.read_text(encoding="utf-8").replace("km/404.html", "km/index.html")).replace('data-base="./"', f'data-base="{urlsplit(URL).path}"'), encoding="utf-8", newline="\n")
        pages = [p.relative_to(self.out).as_posix() for p in self.made if p.name != "404.html"]
        (self.out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(f"<url><loc>{URL}{p}</loc></url>\n" for p in pages) + "</urlset>\n", encoding="utf-8")


def check(out: Path) -> list:
    """Every link and picture of the finished pages must exist, with its anchor."""
    bad, ids, pages = [], {}, sorted(out.rglob("*.html"))
    read = {p.resolve(): p.read_text(encoding="utf-8") for p in pages}
    for p, text in read.items():
        ids[p] = set(re.findall(r'\bid="([^"]+)"', text))
        if len(re.findall(r"<h1\b", text)) != 1:
            bad.append(f"{p.name}: needs exactly one h1")
        for m in re.findall(r"<img\b[^>]*>", text):
            if " alt=" not in m:
                bad.append(f"{p.name}: a picture has no text")
    prefix = urlsplit(URL).path
    for p, text in read.items():
        for target in re.findall(r'(?:href|src)="([^"]+)"', text):
            u = urlsplit(html.unescape(target))
            if u.scheme:
                if u.scheme != "https":
                    bad.append(f"{p.name}: {target}")
                continue
            path = unquote(u.path)
            f = (out / path[len(prefix):] if path.startswith(prefix) else p.parent / path).resolve() if path else p
            if not f.is_file():
                bad.append(f"{p.relative_to(out.resolve())}: {target} does not exist")
            elif u.fragment and u.fragment not in ids.get(f, ()):
                bad.append(f"{p.relative_to(out.resolve())}: {target} has no such part")
    return bad


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, default=ROOT / "build" / "site")
    a.add_argument("--releases", type=Path)
    a = a.parse_args()
    if a.out.exists():
        if any(a.out.iterdir()) and not (a.out / ".nojekyll").exists():     # never empty a folder that this script did not make
            raise SystemExit(f"{a.out} is not empty and was not made by this script.")
        shutil.rmtree(a.out)
    a.out.mkdir(parents=True)
    site = Site(a.out, json.loads(a.releases.read_text(encoding="utf-8")) if a.releases else None)
    site.build()
    bad = check(a.out)
    print("\n".join(bad) or f"{len(site.made)} pages, all links work: {a.out}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
