import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import { contentFile, fill, site } from "./site.js";

/** "npm run dev": every page is drawn for its address, as prerender.js does for the finished website. */
const pages = () => ({
  name: "tufu-pages",
  configureServer(server) {
    server.middlewares.use(async (req, res, next) => {
      try {
        const path = decodeURIComponent(new URL(req.url, "http://x").pathname).slice(site.base.length);
        const file = contentFile(path);
        if (file) {
          res.setHeader("Content-Type", file.type);
          return res.end(readFileSync(file.path));
        }
        if (path && !path.endsWith("/") && !path.endsWith(".html")) return next();
        const name = path === "" || path.endsWith("/") ? `${path}index.html` : path;
        const page = site.pages.find((p) => p.file === name) ?? site.pages.find((p) => p.file === "404.html");
        const { render } = await server.ssrLoadModule("/src/entry-server.jsx");
        const template = await server.transformIndexHtml(req.url, readFileSync("index.html", "utf-8"));
        res.setHeader("Content-Type", "text/html; charset=utf-8");
        res.end(fill(template, page, render(page.data), true));
      } catch (e) {
        server.ssrFixStacktrace(e);
        next(e);
      }
    });
  },
});

// https://vite.dev/config/
export default defineConfig(({ isSsrBuild }) => ({
  base: site.base,
  appType: "mpa",
  plugins: [react(), pages()],
  build: { modulePreload: { polyfill: false }, copyPublicDir: !isSsrBuild },
}));
