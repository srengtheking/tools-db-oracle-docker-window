import { createContext, useContext, useSyncExternalStore } from "react";

/** What the page shows, the texts of its language, and the addresses. */
export const PageContext = createContext(null);

export function usePage() {
  const { page, showPicture } = useContext(PageContext);
  const home = page.base + (page.lang === "km" ? "km/" : "");
  return { ...page, showPicture, link: (path) => home + path, topic: (id) => `${home}docs/${id}.html`, file: (path) => page.base + path };
}

/** The three choices of a visitor stay in this browser. Nothing is sent anywhere. */
export function save(key, value) {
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
export const useChoice = (key) => useSyncExternalStore(watchRoot, () => document.documentElement.dataset[key], () => undefined);

const small = "(max-width: 860px)";
function watchWidth(changed) {
  const m = matchMedia(small);
  m.addEventListener("change", changed);
  return () => m.removeEventListener("change", changed);
}
export const useSmall = () => useSyncExternalStore(watchWidth, () => matchMedia(small).matches, () => false);
