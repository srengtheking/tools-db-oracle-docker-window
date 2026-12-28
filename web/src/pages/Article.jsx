import { usePage } from "../page.js";
import Html from "../components/Html.jsx";

export default function Article() {
  const { title, html, htmlLang } = usePage();
  return (
    <article>
      <h1>{title}</h1>
      <Html html={html} lang={htmlLang} />
    </article>
  );
}
