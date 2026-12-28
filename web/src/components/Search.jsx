import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { loadSearch } from "../content.js";
import { usePage } from "../hooks.js";
import { find } from "../search.js";

export default function Search() {
  const { text, lang, topic } = usePage();
  const navigate = useNavigate();
  const dialog = useRef(null), input = useRef(null);
  const [topics, setTopics] = useState(null), [typed, setTyped] = useState("");
  const hits = topics ? find(topics, typed) : [];

  function open() {
    if (dialog.current.open) return;
    dialog.current.showModal();
    input.current.select();
    if (!topics) loadSearch(lang).then(setTopics, () => {});       // only when it is needed
  }
  useEffect(() => {
    function key(e) {
      const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
      if ((e.key === "/" && !typing) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) {
        e.preventDefault();
        open();
      }
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  });

  return (
    <>
      <button className="tool" type="button" onClick={open}>{text.search}<kbd>/</kbd></button>
      <dialog id="search" ref={dialog} aria-label={text.search} onClick={(e) => e.target === dialog.current && dialog.current.close()}>
        <form onSubmit={(e) => { e.preventDefault(); if (hits.length) navigate(topic(hits[0].id)); }}>
          <input ref={input} type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={text.search_hint} aria-label={text.search} />
          <button className="tool" type="button" onClick={() => dialog.current.close()}>{text.close}</button>
        </form>
        <p hidden={!(topics && typed.trim() && !hits.length)}>{text.nothing}</p>
        <ul>{hits.map((h) => <li key={h.id}><Link to={topic(h.id)} onClick={() => dialog.current.close()}><strong>{h.title}</strong><span>{h.part}</span></Link></li>)}</ul>
      </dialog>
    </>
  );
}
