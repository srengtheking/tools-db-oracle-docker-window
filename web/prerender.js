/** Last step of "npm run build". React draws every page once, so that the finished website opens at once and search engines can read it. */
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { pages, render, site } from "./.ssr/entry-server.js";

const template = readFileSync("dist/index.html", "utf-8");
const policy = `<meta http-equiv="Content-Security-Policy" content="default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'">`;

function write(name, text) {
  mkdirSync(dirname(`dist/${name}`), { recursive: true });
  writeFileSync(`dist/${name}`, text);
}

for (const { lang, address } of pages) {
  const drawn = await render(address);
  // React puts <title>, <meta> and <link> first. Their place is in <head>
  const [head] = drawn.match(/^(<title>[^<]*<\/title>|<(meta|link)\b[^>]*>)*/);
  const parts = { "<!--head-->": policy + head, "<!--app-->": drawn.slice(head.length), '<html lang="en">': `<html lang="${lang}">` };
  write(address === "404" ? "404.html" : `${address}/index.html`, template.replace(/<html lang="en">|<!--(head|app)-->/g, (m) => parts[m]));
}

const urls = pages.filter((p) => p.address !== "404").map((p) => `<url><loc>${site.url}${p.address}</loc></url>\n`);
write("sitemap.xml", `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.join("")}</urlset>\n`);
write("robots.txt", `User-agent: *\nAllow: /\nSitemap: ${site.url}sitemap.xml\n`);
rmSync(".ssr", { recursive: true });
console.log(`${pages.length} pages in web/dist`);
