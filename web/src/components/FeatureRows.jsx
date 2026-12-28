import { Link } from "react-router";
import { usePage } from "../hooks.js";
import Picture from "./Picture.jsx";

export default function FeatureRows({ items }) {
  const { text, topic } = usePage();
  return items.map((f) => (
    <section className="row" key={f.name}>
      <div>
        <h2>{f.name}</h2>
        <p>{f.text}</p>
        <p>
          <Link to={topic(f.topic)}>{`${text.guide}: ${f.topicTitle}`}</Link>
        </p>
      </div>
      <Picture image={f.image} />
    </section>
  ));
}
