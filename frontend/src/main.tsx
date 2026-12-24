import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Root from "./Root";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ErrorFallback } from "./components/ErrorFallback";
import "./i18n";
import { initObservability } from "./lib/observability";
import "./styles.css";

initObservability();

// Offline support for the installed app. Production only: in development it would
// serve stale modules over Vite's live reload.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // not fatal: the app works without offline support
    });
  });
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary fallback={<ErrorFallback />}>
      <Root />
    </ErrorBoundary>
  </StrictMode>,
);
