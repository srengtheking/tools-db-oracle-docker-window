# User Guide

One source for the help in the program and for the website: `guide/`.

| | |
|---|---|
| `guide/en/<topic>.md` | English. Every topic must exist here |
| `guide/km/<topic>.md` | Khmer. All topics are translated, but **no native speaker has read them yet**. With only a header, the text stays English, with a notice |
| `guide/images/` | Pictures, made by `python scripts/make-guide-images.py` with sample data only |
| `app/services/guide.py` | Reads, searches and renders the topics. No Qt |
| `app/ui/pages/guide_page.py` | The help in the program |

## A topic

```markdown
---
title: Back up a database
summary: One sentence.
category: backup
order: 1
open: backup
pages: backup
related: restore,scheduler
keywords: expdp export
---
## First heading
```

`open` is the page for the button *Open this page*. `pages` are the pages whose F1 opens this topic.

Used signs: headings, lists, tables, code blocks with a language, `[text](topic#heading)`, pictures, `> [!NOTE]`, `> [!TIP]`, `> [!WARNING]`, and `::: windows` or `::: macos` until `:::` for steps of one system. HTML is shown as text.

A picture opens large with a click, in the program and on the website. After changing a text run `python scripts/build-site.py` and commit `web/content`.

Error topics have the parts *Meaning, Possible causes, Check safely, Solution, In TUFU DB Tools*. Never recommend a command that can delete data, or that turns off a protection.

`tests/test_guide.py` finds broken links, pictures and pages, and Khmer topics whose headings, lists or commands no longer fit the English text.
