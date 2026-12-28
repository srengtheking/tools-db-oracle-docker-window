import { redirectDocument } from "react-router";
import { loadPage, split } from "./content.js";
import Layout from "./components/Layout.jsx";
import Article from "./pages/Article.jsx";
import Docs from "./pages/Docs.jsx";
import Downloads from "./pages/Downloads.jsx";
import Failed from "./pages/Failed.jsx";
import Features from "./pages/Features.jsx";
import Home from "./pages/Home.jsx";
import Lost from "./pages/Lost.jsx";
import Topic from "./pages/Topic.jsx";

async function loader({ request, params }) {
  const [lang, path] = split(params["*"] ?? new URL(request.url).pathname.slice(import.meta.env.BASE_URL.length));
  try {
    return await loadPage(lang, path);
  } catch (error) {
    if (import.meta.env.SSR) throw error;
    return redirectDocument(request.url); // the website was renewed meanwhile: open the new page
  }
}

const page = (path, Component) => ({ path, Component, loader });

const pages = () => [
  { index: true, Component: Home, loader },
  page("features", Features),
  page("docs", Docs),
  page("docs/:id", Topic),
  page("installation", Article),
  page("tutorials", Article),
  page("downloads", Downloads),
  page("changelog", Article),
  page("about", Article),
  page("privacy", Article),
];

export const routes = [
  {
    path: "/",
    Component: Layout,
    ErrorBoundary: Failed,
    children: [...pages(), { path: "km", children: pages() }, page("*", Lost)],
  },
];
