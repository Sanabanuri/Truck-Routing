/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API origin when the frontend is hosted apart from Django; empty = same origin. */
  readonly VITE_API_URL?: string;
  /** Sentry DSN; empty = error tracking off. */
  readonly VITE_SENTRY_DSN?: string;
  readonly VITE_SENTRY_TRACES_SAMPLE_RATE?: string;
  readonly VITE_APP_ENV?: string;
  readonly VITE_APP_VERSION?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
