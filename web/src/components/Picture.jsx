import { usePage } from "../page.js";

const newTab = (e) => e.ctrlKey || e.metaKey || e.shiftKey;

/** Also works without JavaScript: it is a link to the picture. */
export default function Picture({ image, first = false }) {
  const { text, file, showPicture } = usePage();
  const src = file(`images/${image.src}`);
  function click(e) {
    if (newTab(e)) return;
    e.preventDefault();
    showPicture({ src, alt: image.alt });
  }
  return (
    <figure>
      <a className="shot" href={src} title={text.enlarge} onClick={click}><img src={src} alt={image.alt} width={image.width} height={image.height} loading={first ? undefined : "lazy"} /></a>
      <figcaption>{image.alt}</figcaption>
    </figure>
  );
}
