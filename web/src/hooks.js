import { createContext, useContext, useSyncExternalStore } from "react";
import { useMatches } from "react-router";
import { site } from "./content.js";

/** Shows a picture in a window: showPicture({src, alt}). */
export const PictureContext = createContext(null);
export const useShowPicture = () => useContext(PictureContext);

/** The content of the open page, the texts of its language, and the addresses in this language. */
export function usePage() {
  const page = useMatches().at(-1).loaderData;
  const home = page.lang === "km" ? "/km" : "/";
  const link = (path) => (path ? `${home === "/" ? "" : home}/${path}` : home);
  return { ...page, text: site.text[page.lang], repo: site.repo, link, topic: (id) => link(`docs/${id}`) };
}

/** The three choices of a visitor stay in this browser. Nothing is sent anywhere. */
export function save(key, value) {
  document.documentElement.dataset[key] = value;
  try {
    localStorage.setItem(key, value);
  } catch {
    /* private window */
  }
}

function watchRoot(changed) {
  const o = new MutationObserver(changed);
  o.observe(document.documentElement, { attributes: true });
  return () => o.disconnect();
}

/** A choice that public/theme.js put on <html> before the page was drawn: theme, os or side. */
export const useChoice = (key) =>
  useSyncExternalStore(watchRoot, () => document.documentElement.dataset[key], () => undefined);

const small = "(max-width: 860px)";
function watchWidth(changed) {
  const m = matchMedia(small);
  m.addEventListener("change", changed);
  return () => m.removeEventListener("change", changed);
}
export const useSmall = () =>
  useSyncExternalStore(watchWidth, () => matchMedia(small).matches, () => false);
