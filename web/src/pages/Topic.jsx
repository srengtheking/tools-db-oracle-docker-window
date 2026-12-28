import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { save, useChoice, usePage, useSmall } from "../hooks.js";
import Text from "../components/Text.jsx";
import Lost from "./Lost.jsx";

/** Hidden and shown with a button. Remembered on a wide screen, closed at first on a phone. */
function useTopicList() {
  const small = useSmall(), side = useChoice("side");
  const [open, setOpen] = useState(false);
  const seen = small ? open : side !== "off";
  function toggle() {
    if (small) return setOpen(!open);
    save("side", seen ? "off" : "on");
  }
  return { open, seen, toggle };
}

function SystemChoice() {
  const { text } = usePage();
  const system = useChoice("os");
  return (
    <div className="ospick">
      <span>{text.system}</span>
      {[["windows", "Windows"], ["macos", "macOS"], ["all", text.all]].map(([key, label]) => (
        <button key={key} type="button" aria-pressed={key === system} onClick={() => save("os", key)}>{label}</button>
      ))}
    </div>
  );
}

function TopicList() {
  const { text, id, category, topic } = usePage();
  const list = useRef(null), small = useSmall();
  useEffect(() => {
    const now = list.current.querySelector("[aria-current]");
    if (now && !small) list.current.scrollTop = Math.max(0, now.offsetTop - list.current.offsetTop - 160);
  }, [small]);
  return (
    <nav className="side" id="side" ref={list} aria-label={text.docs_title}>
      {text.categories.map((c) => (
        <details key={c.key} open={c.key === category}>
          <summary>{c.name}</summary>
          <ul>{c.topics.map((t) => <li key={t.id}><Link to={topic(t.id)} aria-current={t.id === id ? "page" : undefined}>{t.title}</Link></li>)}</ul>
        </details>
      ))}
    </nav>
  );
}

const Step = ({ label, to }) => {
  const { topic } = usePage();
  return to && <Link to={topic(to.id)}><small>{label}</small>{to.title}</Link>;
};

export default function Topic() {
  const { view, text, lang, title, summary, category, blocks, blocksLang, systems, headings, related, before, after, link, topic } = usePage();
  const list = useTopicList();
  if (view === "Lost") return <Lost />;
  return (
    <div className={list.open ? "docs topics" : "docs"}>
      <TopicList />
      <article>
        <button className="tool sidetoggle" type="button" aria-controls="side" aria-expanded={list.seen} onClick={list.toggle}>{text.topic_list}</button>
        <p className="crumbs"><Link to={link("docs")}>{text.docs_title}</Link> › {text.categories.find((c) => c.key === category).name}</p>
        <h1>{title}</h1>
        <p className="lead">{summary}</p>
        {blocksLang !== lang && <div className="note"><p>{text.untranslated}</p></div>}
        {systems && <SystemChoice />}
        <Text blocks={blocks} lang={blocksLang} />
        <div className="beside"><Step label={text.previous} to={before} /><Step label={text.next} to={after} /></div>
      </article>
      <aside className="toc">
        {headings.length > 0 && <><h2>{text.toc}</h2><ul>{headings.map(([anchor, name]) => <li key={anchor}><Link to={`#${anchor}`}>{name}</Link></li>)}</ul></>}
        {related.length > 0 && <><h2>{text.related}</h2><ul>{related.map((t) => <li key={t.id}><Link to={topic(t.id)}>{t.title}</Link></li>)}</ul></>}
      </aside>
    </div>
  );
}
