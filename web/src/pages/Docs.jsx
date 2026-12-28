import { Fragment } from "react";
import { usePage } from "../page.js";
import { Topics } from "../components/Lists.jsx";

export default function Docs() {
  const { text, categories } = usePage();
  return (
    <>
      <h1>{text.docs_title}</h1>
      <p className="lead">{text.docs_lead}</p>
      {categories.map((c) => <Fragment key={c.name}><h2>{c.name}</h2><Topics items={c.topics.map((t) => ({ ...t, text: t.summary }))} /></Fragment>)}
    </>
  );
}
