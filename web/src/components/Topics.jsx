import { Link } from "react-router";
import { usePage } from "../hooks.js";

/** Topics of the guide with one sentence each. items: [{id, title, text}] */
export default function Topics({ items }) {
  const { topic } = usePage();
  return (
    <ul className="ways">
      {items.map((t) => (
        <li key={t.id}>
          <Link to={topic(t.id)}>
            <strong>{t.title}</strong>
            <span>{t.text}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
