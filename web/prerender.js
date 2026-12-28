/** Last step of "npm run build": every page as finished HTML, so it works at once, without JavaScript and for search engines. */
import {
  copyFileSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname } from "node:path";
import { contentFile, fill, site } from "./site.js";
import { render } from "./.ssr/entry-server.js";

const template = readFileSync("dist/index.html", "utf-8");
const put = (name) => (
  mkdirSync(dirname(`dist/${name}`), { recursive: true }),
  `dist/${name}`
);

for (const page of site.pages)
  writeFileSync(put(page.file), fill(template, page, render(page.data)));
for (const name of [
  "icon.png",
  "search.json",
  "km/search.json",
  ...readdirSync("content/images").map((f) => `images/${f}`),
])
  copyFileSync(contentFile(name).path, put(name));
const found = site.pages.filter((p) => p.key);
writeFileSync(
  "dist/sitemap.xml",
  `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${found.map((p) => `<url><loc>${site.url}${p.file}</loc></url>\n`).join("")}</urlset>\n`,
);
writeFileSync(
  "dist/robots.txt",
  `User-agent: *\nAllow: /\nSitemap: ${site.url}sitemap.xml\n`,
);
rmSync(".ssr", { recursive: true });
console.log(`${site.pages.length} pages in web/dist`);
