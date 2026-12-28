import { Link } from "react-router";
import { usePage } from "../hooks.js";

export default function Footer() {
  const { text, link, repo } = usePage();
  return (
    <footer>
      <div>
        <p>{text.foot}</p>
        <p>
          <Link to={link("about")}>{text.nav.about}</Link> <Link to={link("privacy")}>{text.privacy}</Link> <a href={repo} rel="noopener">GitHub</a>
        </p>
      </div>
    </footer>
  );
}
