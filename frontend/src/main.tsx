import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Root from "./Root";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ErrorFallback } from "./components/ErrorFallback";
import "./i18n";
import { initObservability } from "./lib/observability";
import "./styles.css";

initObservability();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary fallback={<ErrorFallback />}>
      <Root />
    </ErrorBoundary>
  </StrictMode>,
);
