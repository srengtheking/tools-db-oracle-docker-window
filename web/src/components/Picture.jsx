import { image as address } from "../content.js";
import { usePage, useShowPicture } from "../hooks.js";

/** Also works without JavaScript: it is a link to the picture. */
export default function Picture({ image, first = false }) {
  const { text } = usePage();
  const showPicture = useShowPicture();
  const src = address(image.src);
  function click(e) {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return; // a new tab
    e.preventDefault();
    showPicture({ src, alt: image.alt });
  }
  return (
    <figure>
      <a className="shot" href={src} title={text.enlarge} onClick={click}>
        <img src={src} alt={image.alt} width={image.width} height={image.height} loading={first ? undefined : "lazy"} />
      </a>
      <figcaption>{image.alt}</figcaption>
    </figure>
  );
}
