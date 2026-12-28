import { usePage } from "../hooks.js";
import FeatureRows from "../components/FeatureRows.jsx";
import Points from "../components/Points.jsx";
import Topics from "../components/Topics.jsx";

export default function Features() {
  const { text, features, more, cannot } = usePage();
  return (
    <>
      <h1>{text.features_title}</h1>
      <p className="lead">{text.features_lead}</p>
      <FeatureRows items={features} />
      <h2>{text.also}</h2>
      <Topics items={more.map(([title, what, id]) => ({ id, title, text: what }))} />
      <h2>{text.limits}</h2>
      <Points items={cannot} />
    </>
  );
}
