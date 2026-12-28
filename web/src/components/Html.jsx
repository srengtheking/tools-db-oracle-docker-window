import { memo } from "react";
import { usePage } from "../page.js";

/** A text of the guide. scripts/build-site.py made it from Markdown and escaped everything else. */
const Text = memo(({ html, lang }) => (
  <div lang={lang} dangerouslySetInnerHTML={{ __html: html }} />
));

export default function Html({ html, lang }) {
  const { text, showPicture } = usePage();
  function click(e) {
    const copy = e.target.closest("button.copy"),
      shot = e.target.closest("a.shot");
    if (copy) {
      navigator.clipboard
        .writeText(copy.parentElement.querySelector("code").textContent)
        .then(() => {
          copy.textContent = text.copied;
          setTimeout(() => {
            copy.textContent = text.copy;
          }, 1500);
        });
    } else if (shot && !(e.ctrlKey || e.metaKey || e.shiftKey)) {
      e.preventDefault();
      showPicture({ src: shot.href, alt: shot.querySelector("img").alt });
    }
  }
  return (
    <div onClick={click}>
      <Text html={html} lang={lang} />
    </div>
  );
}
