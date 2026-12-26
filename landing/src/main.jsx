import { createRoot, hydrateRoot } from "react-dom/client";
import "@fontsource/instrument-serif/400.css";
import "@fontsource/instrument-serif/400-italic.css";
import "@fontsource-variable/doto";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/noto-sans-tamil";
import "@fontsource-variable/noto-serif-tamil";
import "./style.css";
import App from "./App.jsx";

const root = document.getElementById("root");
const app = <App lang={document.documentElement.lang} />;
if (root.firstChild) hydrateRoot(root, app);
else createRoot(root).render(app);
