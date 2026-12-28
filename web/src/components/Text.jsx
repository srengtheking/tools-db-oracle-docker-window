import { useRef, useState } from "react";
import { Link } from "react-router";
import { usePage } from "../hooks.js";
import Picture from "./Picture.jsx";

const SYSTEMS = { windows: "Windows", macos: "macOS" };

/** Inside the website, or to another one. */
function Anchor({ to, href, children }) {
  const { link } = usePage();
  return to ? <Link to={link(to)}>{children}</Link> : <a href={href} rel="noopener">{children}</a>;
}

function Code({ children }) {
  const { text } = usePage();
  const code = useRef(null);
  const [copied, setCopied] = useState(false);
  async function copy() {
    await navigator.clipboard.writeText(code.current.textContent);
    setCopied(true);
    setTimeout(setCopied, 1500, false);
  }
  return (
    <div className="codebox">
      <pre className="code"><code ref={code}>{children}</code></pre>
      <button className="copy" type="button" onClick={copy}>{copied ? text.copied : text.copy}</button>
    </div>
  );
}

function Note({ kind, title, children }) {
  return <div className={`note ${kind}`}><strong>{title}</strong>{children}</div>;
}

/** Steps for one system. The choice of the visitor hides the others (index.css). */
function Only({ system, children }) {
  return <div className={`os ${system}`}><span className="osname">{SYSTEMS[system]}</span>{children}</div>;
}

const Table = ({ children }) => <div className="table"><table>{children}</table></div>;
const Image = ({ src, alt, width, height }) => <Picture image={{ src, alt, width, height }} />;

/** Blocks with a component of their own. The rest are plain elements: p, h2, ul, b ... */
const COMPONENTS = { a: Anchor, pre: Code, note: Note, only: Only, table: Table, picture: Image };

function Block({ type, children, ...rest }) {
  const Component = COMPONENTS[type] ?? type;
  return <Component {...rest}><Blocks items={children} /></Component>;
}

function Blocks({ items }) {
  // The text never changes while it is shown, so the position is a good key
  return items.map((x, i) => (typeof x === "string" ? x : <Block key={i} {...x} />));
}

/** A text of the guide or of a page. */
export default function Text({ blocks, lang }) {
  return <div lang={lang}><Blocks items={blocks} /></div>;
}
