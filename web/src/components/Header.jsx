import { useState } from "react";
import { Link, NavLink } from "react-router";
import icon from "../../content/icon.png";
import { save, usePage } from "../hooks.js";
import Search from "./Search.jsx";

const PAGES = ["", "features", "docs", "installation", "tutorials", "downloads", "changelog", "about"];

function changeTheme() {
  const { theme } = document.documentElement.dataset;
  const dark = theme ? theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  save("theme", dark ? "light" : "dark");
}

export default function Header() {
  const { text, lang, path, view, repo, link } = usePage();
  const [open, setOpen] = useState(false);
  const other = lang === "en" ? "km" : "en";
  const same = view === "Lost" ? "" : path; // a missing page has no translation
  return (
    <header className="top">
      <div className="bar">
        <Link className="brand" to={link("")}><img src={icon} width="32" height="32" alt="" />TUFU DB Tools</Link>
        <button className="tool menu" type="button" aria-expanded={open} aria-controls="nav" onClick={() => setOpen(!open)}>{text.menu}</button>
        <nav id="nav" className={open ? "open" : undefined}>
          {PAGES.map((name) => <NavLink key={name} to={link(name)} end>{text.nav[name || "index"]}</NavLink>)}
          <a href={repo} rel="noopener">GitHub</a>
        </nav>
        <Search />
        <button className="tool" type="button" title={text.theme} aria-label={text.theme} onClick={changeTheme}>
          <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M10 3a7 7 0 0 1 0 14z" fill="currentColor" /></svg>
        </button>
        <Link className="tool" to={`/${[other === "km" && "km", same].filter(Boolean).join("/")}`} lang={other} hrefLang={other}>{text.language}</Link>
      </div>
    </header>
  );
}
