/** The texts, as data. scripts/build-site.py makes the folder content/ from the guide of the program. */
import site from "../content/site.json";

export { site };

const files = import.meta.glob("../content/pages/**/*.json", { import: "default" });
const searches = import.meta.glob("../content/search/*.json", { import: "default" });
const images = import.meta.glob("../content/images/*.jpg", { import: "default", query: "?url", eager: true });

const fileOf = (lang, path) => `../content/pages/${lang}/${path || "index"}.json`;

/** The content of one page, loaded when it is opened. An unknown address gets the page "not found". */
export const loadPage = (lang, path) => (files[fileOf(lang, path)] ?? files[fileOf("en", "404")])();
export const loadSearch = (lang) => searches[`../content/search/${lang}.json`]();
export const image = (name) => images[`../content/images/${name}`];

/** "km/docs/backup" → ["km", "docs/backup"] */
export function split(address) {
  const [, km, path] = address.match(/^\/?(km(?=\/|$))?\/?(.*?)\/?$/);
  return [km ?? "en", path];
}

/** Every page of the website, for prerender.js. */
export const pages = Object.keys(files).map((file) => {
  const [, lang, name] = file.match(/pages\/(\w+)\/(.+)\.json$/);
  const path = name === "index" ? "" : name;
  return { lang, address: lang === "en" ? path : [lang, path].filter(Boolean).join("/") };
});
