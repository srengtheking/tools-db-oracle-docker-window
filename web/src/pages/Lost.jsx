import { usePage } from "../page.js";

export default function Lost() {
  const { text, link } = usePage();
  return <><h1>{text.lost}</h1><p><a className="button main" href={link("index.html")}>{text.home}</a></p></>;
}
