import { useEffect, useRef, useState } from "react";
import { Outlet, ScrollRestoration } from "react-router";
import { PictureContext, usePage } from "../hooks.js";
import Footer from "./Footer.jsx";
import Head from "./Head.jsx";
import Header from "./Header.jsx";
import PictureDialog from "./PictureDialog.jsx";

const NARROW = ["Article", "Lost"];

/** What every page has around it. */
export default function Layout() {
  const { text, lang, path, view } = usePage();
  const [picture, showPicture] = useState(null);
  const main = useRef(null);
  const address = `${lang}/${path}`;
  const last = useRef(address);
  useEffect(() => {
    if (last.current === address) return;
    last.current = address;
    main.current.focus({ preventScroll: true }); // a screen reader starts at the new page
  }, [address]);
  function skip(e) {
    e.preventDefault();
    main.current.focus();
  }
  return (
    <PictureContext value={showPicture}>
      <Head />
      <a className="skip" href="#main" onClick={skip}>
        {text.skip}
      </a>
      <Header key={address} />
      <main
        key={`main ${address}`}
        id="main"
        ref={main}
        tabIndex={-1}
        className={NARROW.includes(view) ? "page narrow" : "page"}
      >
        <Outlet />
      </main>
      <Footer />
      <PictureDialog picture={picture} onClose={() => showPicture(null)} />
      <ScrollRestoration />
    </PictureContext>
  );
}
