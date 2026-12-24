/**
 * A small history-API router: the app has a dozen flat pages, which doesn't
 * justify a routing dependency.
 */
import { useSyncExternalStore } from "react";

const listeners = new Set<() => void>();

function subscribe(cb: () => void) {
  listeners.add(cb);
  window.addEventListener("popstate", cb);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("popstate", cb);
  };
}

/** Same-origin paths only: anything else is ignored. */
export function navigate(to: string, { replace = false } = {}) {
  if (!to.startsWith("/") || to.startsWith("//")) return;
  const current = window.location.pathname + window.location.search + window.location.hash;
  if (to === current) return;
  window.history[replace ? "replaceState" : "pushState"](null, "", to);
  listeners.forEach((l) => l());
  if (!replace) window.scrollTo({ top: 0 });
}

export function usePath(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}

export function useSearch(): string {
  return useSyncExternalStore(subscribe, () => window.location.search);
}
