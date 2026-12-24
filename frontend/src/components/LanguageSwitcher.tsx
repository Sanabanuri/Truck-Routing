import { useTranslation } from "react-i18next";
import { LANGUAGES } from "../i18n";

export function LanguageSwitcher() {
  const { t, i18n } = useTranslation();
  return (
    <select
      value={i18n.resolvedLanguage}
      onChange={(e) => void i18n.changeLanguage(e.target.value)}
      aria-label={t("language.label")}
      title={t("language.label")}
      className="h-8 rounded-full border border-line-2 bg-panel px-3 text-[13px] text-ink-2 transition hover:bg-hover hover:text-ink"
    >
      {LANGUAGES.map((l) => (
        <option key={l.code} value={l.code} lang={l.code}>
          {l.label}
        </option>
      ))}
    </select>
  );
}
