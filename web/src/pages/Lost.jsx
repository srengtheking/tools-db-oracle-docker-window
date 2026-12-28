import { Link } from "react-router";
import { usePage } from "../hooks.js";

export default function Lost() {
  const { text, link } = usePage();
  return <><h1>{text.lost}</h1><p><Link className="button main" to={link("")}>{text.home}</Link></p></>;
}
