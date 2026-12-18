import { useTranslation } from "react-i18next";

/** Shown by the top-level error boundary instead of a blank page. */
export function ErrorFallback() {
  const { t } = useTranslation();
  return (
    <div role="alert" className="grid h-dvh place-content-center gap-4 bg-paper p-8 text-center font-sans text-ink">
      <p>{t("errors.unexpected")}</p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="justify-self-center rounded-lg bg-sign px-4 py-2 font-medium text-white"
      >
        {t("errors.reload")}
      </button>
    </div>
  );
}
