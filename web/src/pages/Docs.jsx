import { Fragment } from "react";
import { usePage } from "../hooks.js";
import Topics from "../components/Topics.jsx";

export default function Docs() {
  const { text } = usePage();
  return (
    <>
      <h1>{text.docs_title}</h1>
      <p className="lead">{text.docs_lead}</p>
      {text.categories.map((c) => <Fragment key={c.name}><h2>{c.name}</h2><Topics items={c.topics.map((t) => ({ ...t, text: t.summary }))} /></Fragment>)}
    </>
  );
}
