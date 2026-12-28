import { usePage } from "../hooks.js";
import Text from "../components/Text.jsx";

/** A page of text: About, Installation, Tutorials, Changelog, Privacy. */
export default function Article() {
  const { title, blocks, blocksLang } = usePage();
  return (
    <article>
      <h1>{title}</h1>
      <Text blocks={blocks} lang={blocksLang} />
    </article>
  );
}
