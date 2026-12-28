import { useEffect } from "react";
import { image, site } from "../content.js";
import { usePage } from "../hooks.js";

/** Title and description of the page. React moves these tags into <head>. */
export default function Head() {
  const { title, summary, lang, path, view } = usePage();
  const address = (language) => site.url + [language === "km" && "km", path].filter(Boolean).join("/");
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  return (
    <>
      <title>{view === "Home" ? title : `${title} – TUFU DB Tools`}</title>
      <meta name="description" content={summary} />
      <meta property="og:title" content={title} />
      <meta property="og:description" content={summary} />
      <meta property="og:image" content={new URL(image("dashboard.jpg"), site.url).href} />
      {view !== "Lost" && (
        <>
          <link rel="canonical" href={address(lang)} />
          <link rel="alternate" hrefLang="en" href={address("en")} />
          <link rel="alternate" hrefLang="km" href={address("km")} />
        </>
      )}
    </>
  );
}
