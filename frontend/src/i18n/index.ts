import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";
import { ar } from "./locales/ar";
import { en } from "./locales/en";
import { ur } from "./locales/ur";

/** UI languages. Urdu and Arabic are right-to-left. */
export const LANGUAGES = [
  { code: "en", label: "English", dir: "ltr" },
  { code: "ur", label: "اردو", dir: "rtl" },
  { code: "ar", label: "العربية", dir: "rtl" },
] as const;

export type LanguageCode = (typeof LANGUAGES)[number]["code"];

const STORAGE_KEY = "lang";

export function directionOf(code: string): "ltr" | "rtl" {
  return LANGUAGES.find((l) => l.code === code)?.dir ?? "ltr";
}

/** Keep <html lang dir> in sync: the browser, CSS logical properties and fonts follow it. */
function applyToDocument(code: string | undefined) {
  const lang = LANGUAGES.some((l) => l.code === code) ? (code as LanguageCode) : "en";
  document.documentElement.lang = lang;
  document.documentElement.dir = directionOf(lang);
}

i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources: { en: { translation: en }, ur: { translation: ur }, ar: { translation: ar } },
    fallbackLng: "en",
    supportedLngs: LANGUAGES.map((l) => l.code),
    load: "languageOnly",
    interpolation: { escapeValue: false }, // React escapes output already
    detection: {
      // ?lang=ur wins (shareable), then the saved choice, then the browser's languages.
      order: ["querystring", "localStorage", "navigator"],
      lookupQuerystring: "lang",
      lookupLocalStorage: STORAGE_KEY,
      caches: ["localStorage"],
    },
  });

i18n.on("languageChanged", applyToDocument);
applyToDocument(i18n.resolvedLanguage);

export default i18n;
