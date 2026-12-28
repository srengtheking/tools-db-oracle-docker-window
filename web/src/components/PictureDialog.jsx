import { useEffect, useRef, useState } from "react";
import { usePage } from "../hooks.js";

/** A picture in a window of its own. A click shows it in full size. */
export default function PictureDialog({ picture, onClose }) {
  const { text } = usePage();
  const dialog = useRef(null);
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (picture) dialog.current.showModal();
  }, [picture]);
  function reset() {
    setFull(false);
    onClose();
  }
  function close() {
    dialog.current.close();
    reset();
  }
  return (
    <dialog id="picture" ref={dialog} className={full ? "full" : undefined} aria-label={picture?.alt} onClose={reset} onClick={(e) => e.target === dialog.current && close()}>
      {picture && <img src={picture.src} alt={picture.alt} onClick={() => setFull(!full)} />}
      <p><span>{picture?.alt}</span><button className="tool" type="button" onClick={close}>{text.close}</button></p>
    </dialog>
  );
}
