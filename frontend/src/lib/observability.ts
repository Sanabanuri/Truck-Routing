/**
 * Error tracking. Enabled only when VITE_SENTRY_DSN is set at build time, so
 * local development and forks send nothing. The Sentry SDK is loaded as a
 * separate chunk only when enabled, keeping it out of the main bundle.
 */

type SentryModule = typeof import("@sentry/react");

let sentry: Promise<SentryModule> | null = null;

export function initObservability(): boolean {
  const dsn = import.meta.env.VITE_SENTRY_DSN;
  if (!dsn) return false;
  sentry = import("@sentry/react").then((S) => {
    S.init({
      dsn,
      environment: import.meta.env.VITE_APP_ENV || import.meta.env.MODE,
      release: import.meta.env.VITE_APP_VERSION || undefined,
      tracesSampleRate: Number(import.meta.env.VITE_SENTRY_TRACES_SAMPLE_RATE || 0),
    });
    return S;
  });
  return true;
}

/** Report an error caught by the app (e.g. by the error boundary). No-op when tracking is off. */
export function reportError(error: unknown, extra?: Record<string, unknown>): void {
  void sentry?.then((S) => S.captureException(error, extra ? { extra } : undefined));
}
