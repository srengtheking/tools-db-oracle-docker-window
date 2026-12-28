import { useEffect, useRef, useState } from "react";
import { save, useChoice, usePage, useSmall } from "../page.js";
import Html from "../components/Html.jsx";

/** Hidden and shown with a button. Remembered on a wide screen, closed at first on a phone. */
function useTopicList() {
  const small = useSmall(), side = useChoice("side");
  const [open, setOpen] = useState(false);
  const seen = small ? open : side !== "off";
  function toggle() {
    if (small) return setOpen(!open);
    document.documentElement.dataset.side = seen ? "off" : "on";
    save("side", seen ? "off" : "on");
  }
  return { open, seen, toggle };
}

function SystemChoice() {
  const { text } = usePage();
  const system = useChoice("os");
  function choose(key) {
    document.documentElement.dataset.os = key;
    save("os", key);
  }
  return (
    <div className="ospick">
      <span>{text.system}</span>
      {[["windows", "Windows"], ["macos", "macOS"], ["all", text.all]].map(([key, label]) => (
        <button key={key} type="button" aria-pressed={key === system} onClick={() => choose(key)}>{label}</button>
      ))}
    </div>
  );
}

function TopicList() {
  const { text, id, category, categories, topic } = usePage();
  const list = useRef(null), small = useSmall();
  useEffect(() => {
    const now = list.current.querySelector("[aria-current]");
    if (now && !small) list.current.scrollTop = Math.max(0, now.offsetTop - list.current.offsetTop - 160);
  }, [small]);
  return (
    <nav className="side" id="side" ref={list} aria-label={text.docs_title}>
      {categories.map((c) => (
        <details key={c.key} open={c.key === category}>
          <summary>{c.name}</summary>
          <ul>{c.topics.map((t) => <li key={t.id}><a href={topic(t.id)} aria-current={t.id === id ? "page" : undefined}>{t.title}</a></li>)}</ul>
        </details>
      ))}
    </nav>
  );
}

const Step = ({ label, to }) => {
  const { topic } = usePage();
  return to && <a href={topic(to.id)}><small>{label}</small>{to.title}</a>;
};

export default function Topic() {
  const { text, lang, title, category, categories, html, htmlLang, systems, headings, related, before, after, link, topic, lead } = usePage();
  const list = useTopicList();
  return (
    <div className={list.open ? "docs topics" : "docs"}>
      <TopicList />
      <article>
        <button className="tool sidetoggle" type="button" aria-controls="side" aria-expanded={list.seen} onClick={list.toggle}>{text.topic_list}</button>
        <p className="crumbs"><a href={link("docs/index.html")}>{text.docs_title}</a> › {categories.find((c) => c.key === category).name}</p>
        <h1>{title}</h1>
        <p className="lead">{lead}</p>
        {htmlLang !== lang && <div className="note"><p>{text.untranslated}</p></div>}
        {systems && <SystemChoice />}
        <Html html={html} lang={htmlLang} />
        <div className="beside"><Step label={text.previous} to={before} /><Step label={text.next} to={after} /></div>
      </article>
      <aside className="toc">
        {headings.length > 0 && <><h2>{text.toc}</h2><ul>{headings.map(([anchor, name]) => <li key={anchor}><a href={`#${anchor}`}>{name}</a></li>)}</ul></>}
        {related.length > 0 && <><h2>{text.related}</h2><ul>{related.map((t) => <li key={t.id}><a href={topic(t.id)}>{t.title}</a></li>)}</ul></>}
      </aside>
    </div>
  );
}
