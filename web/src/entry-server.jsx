import { StrictMode } from "react";
import { renderToString } from "react-dom/server";
import {
  createStaticHandler,
  createStaticRouter,
  StaticRouterProvider,
} from "react-router";
import { site } from "./content.js";
import { routes } from "./routes.jsx";

export { pages, site } from "./content.js";

const handler = createStaticHandler(routes, {
  basename: import.meta.env.BASE_URL,
});

/** One page as text, for prerender.js. */
export async function render(address) {
  const context = await handler.query(new Request(site.url + address));
  if (context.errors) throw Object.values(context.errors)[0];
  return renderToString(
    <StrictMode>
      <StaticRouterProvider
        router={createStaticRouter(handler.dataRoutes, context)}
        context={context}
        hydrate={false}
      />
    </StrictMode>,
  );
}
