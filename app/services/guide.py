"""
The user guide: one set of Markdown files (guide/en, guide/km) for the Help Center and for the website. No Qt here.

A file starts with 'key: value' lines between two '---' lines, then Markdown: headings, paragraphs, lists, tables,
``` code ```, ![pictures](name.jpg), [links](other-topic), and
    > [!WARNING] text            also NOTE, TIP
    ::: windows ... :::          only for that system: windows, macos
A link to another topic is its id. Text is always escaped, so a guide file cannot bring its own HTML.
"""

import html
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from app.utils import get_resource_dir

CATEGORIES = [   # id, English, Khmer
    ("start", "Getting Started", "ចាប់ផ្តើម"), ("container", "Oracle in Docker", "Oracle ក្នុង Docker"), ("connect", "Connections and SQL", "ការតភ្ជាប់ និង SQL"),
    ("backup", "Backup and Restore", "បម្រុងទុក និងស្តារ"), ("unicode", "Khmer and Unicode", "ខ្មែរ និងយូនីកូដ"), ("app", "The application", "កម្មវិធី"),
    ("trouble", "Troubleshooting", "ដោះស្រាយបញ្ហា"),
]
LANGUAGES = ("en", "km")
NOTES = {"WARNING": ("Warning", "ព្រមាន"), "NOTE": ("Note", "ចំណាំ"), "TIP": ("Tip", "គន្លឹះ")}
OS_NAMES = {"windows": "Windows", "macos": "macOS"}


@dataclass
class Topic:
    id: str
    title: str
    summary: str
    category: str
    order: int
    body: str
    lang: str                                            # language of the body
    open: str = ""                                       # page key of the feature
    pages: List[str] = field(default_factory=list)       # F1 on these pages opens this topic
    related: List[str] = field(default_factory=list)
    keywords: str = ""

    @property
    def headings(self) -> List[Tuple[str, str]]:
        """(anchor, text) of the sections"""
        return [(slug(x), plain(x)) for x in re.findall(r"(?m)^## (.+)$", _no_code(self.body))]


def slug(text: str) -> str:
    return re.sub(r"[^\w\u1780-\u17ff]+", "-", plain(text).lower()).strip("-") or "section"


def plain(text: str) -> str:
    """Inline Markdown as readable text."""
    return re.sub(r"[*`]", "", re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)).strip()


def pictures(t: Topic) -> List[Tuple[str, str]]:
    """(text, file name) of the pictures of a topic."""
    return re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", _no_code(t.body))


def _no_code(text: str) -> str:
    return re.sub(r"(?ms)^```.*?^```", "", text)


def parse(name: str, text: str, lang: str) -> Topic:
    m = re.match(r"---\n(.*?)\n---\n(.*)", text.replace("\r\n", "\n"), re.S)
    if not m:
        raise ValueError(f"{name}: the header is missing")
    head = dict((k.strip(), v.strip()) for k, v in (line.split(":", 1) for line in m.group(1).splitlines() if line.strip()))
    words = lambda key: [x.strip() for x in head.get(key, "").split(",") if x.strip()]
    return Topic(name, head["title"], head.get("summary", ""), head.get("category", ""), int(head.get("order", 0)), m.group(2).strip(), lang,
                 head.get("open", ""), words("pages"), words("related"), head.get("keywords", ""))


def folder() -> Path:
    return get_resource_dir() / "guide"


class Library:
    """All topics in one language. What is not translated stays English, and Topic.lang says so."""

    def __init__(self, lang: str = "en", root: Optional[Path] = None):
        root = root or folder()
        self.lang, self.topics = lang, {}
        order = [c[0] for c in CATEGORIES]
        found = [parse(f.stem, f.read_text(encoding="utf-8"), "en") for f in (root / "en").glob("*.md")]
        for t in sorted(found, key=lambda t: (order.index(t.category), t.order, t.id)):
            f = root / lang / f"{t.id}.md"
            if lang != "en" and f.exists():
                own = parse(t.id, f.read_text(encoding="utf-8"), lang)
                t.title, t.summary = own.title, own.summary or t.summary
                t.keywords += " " + own.keywords
                if own.body:                             # a file with only a header translates the title
                    t.body, t.lang = own.body, lang
            self.topics[t.id] = t
        self._index: Dict[str, Tuple[str, str, str]] = {}

    def __getitem__(self, key: str) -> Topic:
        return self.topics[key]

    def get(self, key: str) -> Optional[Topic]:
        return self.topics.get(key)

    def categories(self) -> List[Tuple[str, str, List[Topic]]]:
        return [(key, km if self.lang == "km" else en, [t for t in self.topics.values() if t.category == key]) for key, en, km in CATEGORIES]

    def category(self, key: str) -> str:
        return next(c[2 if self.lang == "km" else 1] for c in CATEGORIES if c[0] == key)

    def beside(self, key: str) -> Tuple[Optional[Topic], Optional[Topic]]:
        """The topics before and after this one."""
        ids = list(self.topics)
        i = ids.index(key)
        return (self.topics[ids[i - 1]] if i else None), (self.topics[ids[i + 1]] if i + 1 < len(ids) else None)

    def for_page(self, page: str) -> Optional[Topic]:
        """The topic that explains a page of the application."""
        return next((t for t in self.topics.values() if page in t.pages), None)

    def for_text(self, text: str) -> Optional[Topic]:
        """The troubleshooting topic for the first known error code in a message."""
        for code in re.findall(r"\b(?:ORA|LRM)-\d{4,5}\b", text or ""):
            if code.lower() in self.topics:
                return self.topics[code.lower()]
        return None

    def search(self, query: str, limit: int = 30) -> List[Tuple[Topic, str]]:
        """(topic, text around the first hit), best first. Every word must occur. 'ora 1017' also finds ORA-01017."""
        query = re.sub(r"\b(ora|lrm)[\s-]*0*(\d{1,5})\b", lambda m: f"{m.group(1)}-{m.group(2).zfill(5)}", query.lower().strip())
        words = query.split()
        if not words:
            return []
        if not self._index:
            self._index = {t.id: (f"{t.id} {t.title}".lower(), f"{t.keywords} {t.summary}".lower(), text_of(t)) for t in self.topics.values()}
        hits = []
        for key, (title, extra, body) in self._index.items():
            low, score = body.lower(), 0
            for w in words:
                points = 12 * (w in title) + 5 * (w in extra) + min(4, low.count(w))
                if not points:
                    break
                score += points
            else:
                at = max(0, low.find(words[0]) - 50)
                part = body[at:at + 150].strip()
                hits.append((score + 20 * (query in title), key, ("…" if at else "") + part + "…"))
        hits.sort(key=lambda h: -h[0])
        return [(self.topics[key], part) for _, key, part in hits[:limit]]


@lru_cache(maxsize=4)
def library(lang: str = "en") -> Library:
    return Library(lang if lang in LANGUAGES else "en")


def text_of(t: Topic) -> str:
    """The body without Markdown signs, for searching."""
    body = re.sub(r"(?m)^(```\w*|:::.*|#+ |> (\[!\w+\] ?)?|[-*] |\d+\. |\|[-| :]+\|)", "", t.body)
    return re.sub(r"\s+", " ", plain(body.replace("|", " ")))


# ---- Markdown to HTML --------------------------------------------------

class Style:
    """How the blocks become HTML. The website uses this one; the application has its own for Qt's text view."""

    def __init__(self, lang: str = "en"):
        self.lang, self.codes = lang, []

    def link(self, target: str, text: str) -> str:
        return f'<a href="{html.escape(target)}">{text}</a>'

    def heading(self, level: int, anchor: str, text: str) -> str:
        return f'<h{level} id="{anchor}">{text}</h{level}>'

    def code(self, language: str, text: str) -> str:
        return f'<pre class="code"><code data-lang="{html.escape(language)}">{self.colour(language, text)}</code></pre>'

    def colour(self, language: str, text: str) -> str:
        return html.escape(text)

    def note(self, kind: str, title: str, inner: str) -> str:
        return f'<div class="note {kind.lower()}"><strong>{title}</strong>{inner}</div>'

    def only(self, system: str, inner: str) -> str:
        return f'<div class="os {system}"><span class="osname">{OS_NAMES[system]}</span>{inner}</div>'

    def image(self, src: str, alt: str) -> str:
        return f'<figure><img src="{html.escape(src)}" alt="{alt}" loading="lazy"><figcaption>{alt}</figcaption></figure>'

    def table(self, head: List[str], rows: List[List[str]]) -> str:
        return ('<div class="table"><table><thead><tr>' + "".join(f"<th>{c}</th>" for c in head) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


def inline(text: str, style: Style) -> str:
    keep: List[str] = []

    def put(x):
        keep.append(x)
        return f"\x00{len(keep) - 1}\x00"
    text = re.sub(r"`([^`]+)`", lambda m: put(f"<code>{html.escape(m.group(1))}</code>"), text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: put(style.link(html.unescape(m.group(2)), re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", m.group(1)))), text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\w)\*([^*\s][^*]*)\*(?!\w)", r"<i>\1</i>", text)
    while "\x00" in text:
        text = re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], text)
    return text


def render(body: str, style: Optional[Style] = None) -> str:
    style = style or Style()
    return _blocks(body.split("\n"), style)


def _cells(line: str) -> List[str]:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def _blocks(lines: List[str], style: Style) -> str:
    out, i = [], 0
    inl: Callable[[str], str] = lambda x: inline(x, style)
    starts = re.compile(r"^(#{1,4} |```|:::|> ?|[-*] |\d+\. |\||!\[)")
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            text = "\n".join(lines[i + 1:j])
            style.codes.append(text)
            out.append(style.code(line[3:].strip(), text))
            i = j + 1
        elif m := re.match(r"^::: *(\w+)$", line):
            j = i + 1
            while j < len(lines) and lines[j].strip() != ":::":
                j += 1
            out.append(style.only(m.group(1), _blocks(lines[i + 1:j], style)))
            i = j + 1
        elif m := re.match(r"^(#{1,4}) (.+)$", line):
            out.append(style.heading(len(m.group(1)), slug(m.group(2)), inl(m.group(2))))
            i += 1
        elif line.startswith(">"):
            j = i
            while j < len(lines) and lines[j].startswith(">"):
                j += 1
            inner = [x[1:].removeprefix(" ") for x in lines[i:j]]
            m = re.match(r"^\[!(\w+)\] ?(.*)$", inner[0])
            kind = m.group(1) if m else "NOTE"
            if m:
                inner[0] = m.group(2)
            out.append(style.note(kind, NOTES[kind][style.lang == "km"], _blocks(inner, style)))
            i = j
        elif m := re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", line.strip()):
            out.append(style.image(m.group(2), html.escape(m.group(1))))
            i += 1
        elif re.match(r"^([-*]|\d+\.) ", line):
            ordered, items = line[0].isdigit(), []
            mark = re.compile(r"^\d+\. " if ordered else r"^[-*] ")
            while i < len(lines):
                if mark.match(lines[i]):
                    items.append([mark.sub("", lines[i], count=1)])
                elif items and lines[i].startswith("   "):          # belongs to the item above
                    items[-1].append(lines[i][3:])
                elif not lines[i].strip() and i + 1 < len(lines) and lines[i + 1].startswith("   "):
                    items[-1].append("")
                else:
                    break
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inl(x[0])}{_blocks(x[1:], style) if len(x) > 1 else ''}</li>" for x in items) + f"</{tag}>")
        elif line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[-| :]+\|$", lines[i + 1].strip()):
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            out.append(style.table([inl(c) for c in _cells(line)], [[inl(c) for c in _cells(x)] for x in lines[i + 2:j]]))
            i = j
        else:
            j = i + 1
            while j < len(lines) and lines[j].strip() and not starts.match(lines[j]):
                j += 1
            out.append(f"<p>{inl(' '.join(x.strip() for x in lines[i:j]))}</p>")
            i = j
    return "\n".join(out)


def problems(root: Optional[Path] = None, page_keys=()) -> List[str]:
    """Broken links, pictures and page keys, for the tests and the website build."""
    root, bad = root or folder(), []
    for lang in LANGUAGES:
        lib = Library(lang, root)
        for t in lib.topics.values():
            where = f"{lang}/{t.id}"
            targets = re.findall(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)", _no_code(t.body))
            for x in targets + t.related:
                if not x.startswith("https://") and x.split("#")[0] not in lib.topics:
                    bad.append(f"{where}: no topic '{x}'")
            for x in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", t.body):
                if not (root / "images" / x).is_file():
                    bad.append(f"{where}: no picture '{x}'")
            for x in ([t.open] if t.open else []) + t.pages:
                if page_keys and x not in page_keys:
                    bad.append(f"{where}: no page '{x}'")
            if len(re.findall(r"(?m)^:::", t.body)) % 2 or len(re.findall(r"(?m)^\s*```", t.body)) % 2:
                bad.append(f"{where}: a block is not closed")
    for f in (root / "km").glob("*.md"):
        if not (root / "en" / f.name).exists():
            bad.append(f"km/{f.name}: there is no English file")
    return bad
