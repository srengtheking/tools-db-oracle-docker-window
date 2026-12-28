/** The content that scripts/build-site.py prepared, and how a page is put into index.html. */
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const here = (name) => fileURLToPath(new URL(name, import.meta.url));
const read = JSON.parse(readFileSync(here("content/site.json"), "utf-8"));
const kinds = { json: "application/json", jpg: "image/jpeg", png: "image/png" };

export const site = {
  ...read,
  pages: read.pages.map((p) => {
    const file = (p.lang === "km" ? "km/" : "") + p.path;
    return {
      ...p,
      file,
      data: {
        lang: p.lang,
        path: p.path,
        name: p.key,
        view: p.view,
        title: p.title,
        base: read.base,
        repo: read.repo,
        text: read.text[p.lang],
        ...p.props,
      },
    };
  }),
};

/** Pictures and search data that scripts/build-site.py prepared. */
export function contentFile(path) {
  const ours =
    /^(images\/[\w-]+\.jpg|icon\.png|(km\/)?search\.json)$/.test(path) &&
    existsSync(here(`content/${path}`));
  return ours
    ? { path: here(`content/${path}`), type: kinds[path.split(".").pop()] }
    : null;
}

const esc = (s) =>
  String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

/** index.html with the head, the finished HTML and the data of one page. */
export function fill(template, page, body, dev = false) {
  const { url } = site;
  const head = [
    // Vite's development server puts code into the page, so the rule is only in the finished website
    !dev &&
      `<meta http-equiv="Content-Security-Policy" content="default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'">`,
    '<meta name="referrer" content="no-referrer">',
    `<link rel="icon" type="image/png" href="${site.base}icon.png">`,
    `<title>${esc(page.title)}${page.key === "index" ? "" : " – TUFU DB Tools"}</title>`,
    `<meta name="description" content="${esc(page.summary)}">`,
    `<meta property="og:title" content="${esc(page.title)}">`,
    `<meta property="og:description" content="${esc(page.summary)}">`,
    `<meta property="og:image" content="${url}images/dashboard.jpg">`,
    `<link rel="canonical" href="${url}${page.file}">`,
    page.key &&
      `<link rel="alternate" hreflang="en" href="${url}${page.path}">`,
    page.key &&
      `<link rel="alternate" hreflang="km" href="${url}km/${page.path}">`,
  ];
  // Only data, never code. "<" cannot end the script element early
  const data = `<script type="application/json" id="page">${JSON.stringify(page.data).replace(/</g, "\\u003c")}</script>`;
  const parts = {
    '<html lang="en">': `<html lang="${page.lang}">`,
    "<!--head-->": head.filter(Boolean).join("\n    "),
    "<!--app-->": body,
    "<!--data-->": data,
  };
  return template.replace(
    /<html lang="en">|<!--(head|app|data)-->/g,
    (m) => parts[m],
  );
}
