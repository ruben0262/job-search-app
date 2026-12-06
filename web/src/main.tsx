import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// Served with the site rather than from a font host: no third-party request on any page.
import "@fontsource-variable/sora";
import { App } from "./App";
import { LanguageOffer } from "./i18n/offer";
// First, before any page: the browser offers to install the site once, early, and the offer is kept there.
import "./install";
import "./styles.css";
import { paintBars } from "./theme";

// The phone's bars in the page's colour, once its stylesheet is in.
paintBars();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
    <LanguageOffer />
  </StrictMode>,
);
