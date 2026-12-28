import { StrictMode } from "react";
import { createRoot, hydrateRoot } from "react-dom/client";
import { createBrowserRouter, matchRoutes } from "react-router";
import "./index.css";
import App from "./App.jsx";
import { loadPage, split } from "./content.js";
import { routes } from "./routes.jsx";

const basename = import.meta.env.BASE_URL;
const root = document.getElementById("root");
const finished = root.firstElementChild !== null; // prerender.js has drawn this page already

/** React takes the drawn page over, so it needs the same content from the start. */
async function drawnContent() {
  const loaderData = {};
  const create = createBrowserRouter(routes, { basename, hydrationData: { loaderData } });
  const match = matchRoutes(create.routes, location, basename).at(-1);
  create.dispose();
  loaderData[match.route.id] = await loadPage(...split(location.pathname.slice(basename.length)));
  return { loaderData };
}

const router = createBrowserRouter(routes, { basename, hydrationData: finished ? await drawnContent() : undefined });
const app = (
  <StrictMode>
    <App router={router} />
  </StrictMode>
);

if (finished) hydrateRoot(root, app);
else createRoot(root).render(app);
