import { usePage } from "../page.js";

export default function Footer() {
  const { text, link, repo } = usePage();
  return (
    <footer>
      <div>
        <p>{text.foot}</p>
        <p><a href={link("about.html")}>{text.nav.about}</a> <a href={link("privacy.html")}>{text.privacy}</a> <a href={repo} rel="noopener">GitHub</a></p>
      </div>
    </footer>
  );
}
