import { usePage } from "../page.js";
import { FeatureRows, Points, Topics } from "../components/Lists.jsx";
import Picture from "../components/Picture.jsx";

/** One line about what can really be downloaded now. */
function Latest() {
  const { text, latest, version2, link } = usePage();
  if (!latest) return <p className="small">{text.unpublished}</p>;
  return <p className="small">{text.latest}: <a href={link("downloads.html")}>{latest.tag}</a>{` (${latest.date})${version2 ? "" : `. ${text.unpublished}`}`}</p>;
}

export default function Home() {
  const { text, lang, link, picture, systems, features, care, ways } = usePage();
  return (
    <>
      <section className="hero">
        <div className="say">
          <h1 lang={lang}>{text.headline}</h1>
          <p className="lead">{text.description}</p>
          <div className="go"><a className="button main" href={link("downloads.html")}>{text.get}</a><a className="button" href={link("docs/index.html")}>{text.read}</a></div>
          <Latest />
        </div>
        <Picture image={picture} first />
      </section>
      <h2 className="quiet">{text.runs}</h2>
      <ul className="systems">{systems.map(([name, what]) => <li key={name}><strong>{name}</strong><span>{what}</span></li>)}</ul>
      <FeatureRows items={features} />
      <p className="allof"><a className="button" href={link("features.html")}>{text.all_features}</a></p>
      <h2>{text.careful}</h2>
      <Points items={care} />
      <h2>{text.topics}</h2>
      <Topics items={ways.map(([id, title, what]) => ({ id, title, text: what }))} />
    </>
  );
}
