import { usePage } from "../page.js";
import Picture from "./Picture.jsx";

/** Topics with one sentence each. items: [{id, title, text}] */
export function Topics({ items }) {
  const { topic } = usePage();
  return <ul className="ways">{items.map((t) => <li key={t.id}><a href={topic(t.id)}><strong>{t.title}</strong><span>{t.text}</span></a></li>)}</ul>;
}

export const Points = ({ items }) => <ul className="care">{items.map((x) => <li key={x}>{x}</li>)}</ul>;

export function FeatureRows({ items }) {
  const { text, topic } = usePage();
  return items.map((f) => (
    <section className="row" key={f.name}>
      <div><h2>{f.name}</h2><p>{f.text}</p><p><a href={topic(f.topic)}>{`${text.guide}: ${f.topicTitle}`}</a></p></div>
      <Picture image={f.image} />
    </section>
  ));
}
