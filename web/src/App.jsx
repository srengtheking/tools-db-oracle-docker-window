import { useMemo, useState } from "react";
import { PageContext } from "./page.js";
import Header from "./components/Header.jsx";
import Footer from "./components/Footer.jsx";
import PictureDialog from "./components/PictureDialog.jsx";
import Home from "./pages/Home.jsx";
import Features from "./pages/Features.jsx";
import Docs from "./pages/Docs.jsx";
import Topic from "./pages/Topic.jsx";
import Article from "./pages/Article.jsx";
import Downloads from "./pages/Downloads.jsx";
import Lost from "./pages/Lost.jsx";

const VIEWS = { Home, Features, Docs, Topic, Article, Downloads, Lost };
const NARROW = ["Article", "Lost"];

export default function App({ page }) {
  const [picture, showPicture] = useState(null);
  const context = useMemo(() => ({ page, showPicture }), [page]);
  const View = VIEWS[page.view];
  return (
    <PageContext value={context}>
      <a className="skip" href="#main">{page.text.skip}</a>
      <Header />
      <main id="main" className={NARROW.includes(page.view) ? "page narrow" : "page"}>
        <View />
      </main>
      <Footer />
      <PictureDialog picture={picture} onClose={() => showPicture(null)} />
    </PageContext>
  );
}
