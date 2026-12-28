import { existsSync, readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const { url } = JSON.parse(readFileSync(new URL("content/site.json", import.meta.url), "utf-8"));

const base = new URL(url).pathname;

/** "npm run preview" shows dist/about/index.html for /about, as Vercel does. */
const cleanAddresses = {
  name: "clean-addresses",
  configurePreviewServer(server) {
    server.middlewares.use((req, _, next) => {
      const path = new URL(req.url, url).pathname.slice(base.length).replace(/\/$/, "");
      if (/^[\w/-]+$/.test(path)) req.url = base + (existsSync(new URL(`dist/${path}/index.html`, import.meta.url)) ? `${path}/index.html` : "404.html");
      next();
    });
  },
};

// https://vite.dev/config/
export default defineConfig(({ isSsrBuild, isPreview }) => ({
  base,
  appType: isPreview ? "mpa" : "spa", // the finished website has a file for every page
  plugins: [react(), cleanAddresses],
  build: { modulePreload: { polyfill: false }, copyPublicDir: !isSsrBuild },
}));
