import { useState } from "react";
import { save, usePage } from "../page.js";
import Search from "./Search.jsx";

const PAGES = ["index", "features", "docs", "installation", "tutorials", "downloads", "changelog", "about"];

function changeTheme() {
  const { dataset } = document.documentElement;
  const dark = dataset.theme ? dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  dataset.theme = dark ? "light" : "dark";
  save("theme", dataset.theme);
}

export default function Header() {
  const { text, lang, name, path, repo, link, file } = usePage();
  const [open, setOpen] = useState(false);
  const other = lang === "en" ? "km" : "en";
  const same = name ? path : "index.html";                       // a missing page has no translation
  return (
    <header className="top">
      <div className="bar">
        <a className="brand" href={link("index.html")}><img src={file("icon.png")} width="32" height="32" alt="" />TUFU DB Tools</a>
        <button className="tool menu" type="button" aria-expanded={open} aria-controls="nav" onClick={() => setOpen(!open)}>{text.menu}</button>
        <nav id="nav" className={open ? "open" : undefined}>
          {PAGES.map((key) => (
            <a key={key} href={link(key === "docs" ? "docs/index.html" : `${key}.html`)} aria-current={key === name ? "page" : undefined}>{text.nav[key]}</a>
          ))}
          <a href={repo} rel="noopener">GitHub</a>
        </nav>
        <Search />
        <button className="tool" type="button" title={text.theme} aria-label={text.theme} onClick={changeTheme}>
          <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M10 3a7 7 0 0 1 0 14z" fill="currentColor" /></svg>
        </button>
        <a className="tool" href={file((other === "km" ? "km/" : "") + same)} lang={other} hrefLang={other}>{text.language}</a>
      </div>
    </header>
  );
}
