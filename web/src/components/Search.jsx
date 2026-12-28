import { useEffect, useRef, useState } from "react";
import { usePage } from "../page.js";
import { find } from "../search.js";

export default function Search() {
  const { text, link } = usePage();
  const dialog = useRef(null), input = useRef(null);
  const [topics, setTopics] = useState(null), [typed, setTyped] = useState("");
  const hits = topics ? find(topics, typed) : [];

  function open() {
    if (dialog.current.open) return;
    dialog.current.showModal();
    input.current.select();
    if (!topics) fetch(link("search.json")).then((r) => r.json()).then(setTopics, () => {});       // only when it is needed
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
        <form onSubmit={(e) => { e.preventDefault(); if (hits.length) location.href = link(hits[0].url); }}>
          <input ref={input} type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={text.search_hint} aria-label={text.search} />
          <button className="tool" type="button" onClick={() => dialog.current.close()}>{text.close}</button>
        </form>
        <p hidden={!(topics && typed.trim() && !hits.length)}>{text.nothing}</p>
        <ul>{hits.map((h) => <li key={h.id}><a href={link(h.url)}><strong>{h.title}</strong><span>{h.part}</span></a></li>)}</ul>
      </dialog>
    </>
  );
}
