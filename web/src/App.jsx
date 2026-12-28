import { RouterProvider } from "react-router/dom";

/** The pages are in routes.jsx, what surrounds them in components/Layout.jsx. */
export default function App({ router }) {
  return <RouterProvider router={router} />;
}
