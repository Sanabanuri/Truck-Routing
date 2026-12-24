import i18n from "../i18n";
import type { RiskKey } from "../types";

export const RISK: Record<RiskKey, { color: string; level: number }> = {
  low: { color: "#4f9a6c", level: 0 },
  moderate: { color: "#d9a92b", level: 1 },
  high: { color: "#dc7428", level: 2 },
  severe: { color: "#c2382c", level: 3 },
  no_travel: { color: "#5a1d3c", level: 4 },
};

export const RISK_KEYS: RiskKey[] = ["low", "moderate", "high", "severe", "no_travel"];
export const LEVEL_COLORS = RISK_KEYS.map((k) => RISK[k].color);
export const UNKNOWN_COLOR = "#a6a39a";

export function levelColor(level: number | null | undefined): string {
  return level == null || level < 0 ? UNKNOWN_COLOR : LEVEL_COLORS[level];
}

export const BROWSER_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

/**
 * Locale for Intl in the current UI language. Digits stay Latin in every
 * language so road numbers, times and distances read the same everywhere.
 */
function locale(): string {
  return `${i18n.resolvedLanguage ?? "en"}-u-nu-latn`;
}

// Intl formatters are expensive to build; keep one per locale + options.
const cache = new Map<string, Intl.DateTimeFormat | Intl.NumberFormat | Intl.RelativeTimeFormat>();
function dtf(opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = `d|${locale()}|${JSON.stringify(opts)}`;
  let f = cache.get(key) as Intl.DateTimeFormat | undefined;
  if (!f) {
    f = new Intl.DateTimeFormat(locale(), opts);
    cache.set(key, f);
  }
  return f;
}
function nf(digits: number): Intl.NumberFormat {
  const key = `n|${locale()}|${digits}`;
  let f = cache.get(key) as Intl.NumberFormat | undefined;
  if (!f) {
    f = new Intl.NumberFormat(locale(), { maximumFractionDigits: digits, minimumFractionDigits: 0 });
    cache.set(key, f);
  }
  return f;
}

export function num(n: number, digits = 0): string {
  return nf(digits).format(n);
}

export function km(n: number): string {
  return i18n.t("units.km", { n: num(n) });
}

export function tonnes(n: number): string {
  return i18n.t("units.t", { n: num(n, 1) });
}

export function duration(hours: number): string {
  const total = Math.round(hours * 60);
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h === 0) return i18n.t("units.min", { m: num(m) });
  return m === 0 ? i18n.t("units.h", { h: num(h) }) : i18n.t("units.hm", { h: num(h), m: num(m).padStart(2, "0") });
}

const toDate = (iso: string | Date) => (typeof iso === "string" ? new Date(iso) : iso);

/** "Wed 14:00", in `tz` (default: the browser's), naming the zone when it isn't the browser's. */
const LRI = "\u2066"; // left-to-right isolate
const PDI = "\u2069"; // pop directional isolate
const TIME_PARTS = new Set<Intl.DateTimeFormatPartTypes>(["hour", "minute", "dayPeriod"]);

/**
 * Formats a date, keeping "4:58 PM" in reading order inside right-to-left
 * text. Urdu uses a Latin "PM", which the bidi algorithm splits from the
 * digits ("PM 4:58"), so the time is isolated as left-to-right. Arabic's
 * "م" is itself right-to-left and already reads correctly: left alone.
 */
function formatDate(f: Intl.DateTimeFormat, d: Date): string {
  if (i18n.dir() !== "rtl") return f.format(d);
  const parts = f.formatToParts(d);
  if (!parts.some((p) => p.type === "dayPeriod" && /[A-Za-z]/.test(p.value))) return f.format(d);
  const first = parts.findIndex((p) => TIME_PARTS.has(p.type));
  if (first < 0) return f.format(d);
  let last = first;
  parts.forEach((p, i) => {
    if (TIME_PARTS.has(p.type)) last = i;
  });
  return parts.map((p, i) => (i === first ? LRI : "") + p.value + (i === last ? PDI : "")).join("");
}

export function when(iso: string | Date, tz?: string): string {
  const foreign = tz && tz !== BROWSER_TZ;
  return formatDate(dtf({
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: tz || undefined,
    timeZoneName: foreign ? "short" : undefined,
  }), toDate(iso));
}

/** A calendar date, e.g. "31 Dec" (the year only when it isn't this year). */
export function day(iso: string | Date): string {
  const d = toDate(iso);
  const otherYear = d.getFullYear() !== new Date().getFullYear();
  return dtf({ day: "numeric", month: "short", year: otherYear ? "numeric" : undefined }).format(d);
}

/** Date and time, e.g. "Thu 24 Dec, 3:00 PM": for trips that may be days or months away. */
export function dateTime(iso: string | Date): string {
  const d = toDate(iso);
  const otherYear = d.getFullYear() !== new Date().getFullYear();
  return formatDate(
    dtf({
      weekday: "short",
      day: "numeric",
      month: "short",
      year: otherYear ? "numeric" : undefined,
      hour: "numeric",
      minute: "2-digit",
    }),
    d,
  );
}

export function clock(iso: string | Date, tz?: string): string {
  return formatDate(dtf({ hour: "numeric", minute: "2-digit", timeZone: tz || undefined }), toDate(iso));
}

export function weekday(iso: string | Date, tz?: string): string {
  return dtf({ weekday: "short", timeZone: tz || undefined }).format(toDate(iso));
}

/** Short name of a time zone, e.g. "GMT+5" for Asia/Karachi. */
export function tzName(tz: string = BROWSER_TZ): string {
  const parts = dtf({ timeZone: tz, timeZoneName: "short" }).formatToParts(new Date());
  return parts.find((p) => p.type === "timeZoneName")?.value ?? tz;
}

export function shortPlace(label: string): string {
  return label.split(",")[0];
}

/** Value for <input type="datetime-local"> in the browser's timezone. */
export function toLocalInput(d: Date): string {
  const pad = (n: number) => n.toString().padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function nextHour(): Date {
  const d = new Date();
  d.setMinutes(0, 0, 0);
  d.setHours(d.getHours() + 1);
  return d;
}

/** Escape text for the few places that build HTML strings (map popups and markers). */
export function esc(value: unknown): string {
  return String(value).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] as string,
  );
}

/** "Route A" in the UI language (the backend names routes in English). */
export function routeName(name: string): string {
  return i18n.t("route.name", { letter: name.slice(-1) });
}

/** "Fog, wind and heat" in the reader's language (Urdu/Arabic use their own comma and "and"). */
export function list(items: string[]): string {
  return new Intl.ListFormat(locale(), { style: "long", type: "conjunction" }).format(items);
}

/** "Today", "Yesterday", or the date: headings for things grouped by day. */
export function dayLabel(iso: string | Date, now: Date = new Date()): string {
  const d = toDate(iso);
  const midnight = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((midnight(d) - midnight(now)) / 86_400_000);
  if (diff === 0 || diff === -1) {
    const text = new Intl.RelativeTimeFormat(locale(), { numeric: "auto" }).format(diff, "day");
    return text.charAt(0).toLocaleUpperCase(locale()) + text.slice(1);
  }
  return day(d);
}

/** How long ago, e.g. "12 min ago", "3 hours ago", "yesterday". */
export function ago(iso: string | Date, now: number = Date.now()): string {
  const secs = (toDate(iso).getTime() - now) / 1000;
  const key = `r|${locale()}`;
  let f = cache.get(key) as Intl.RelativeTimeFormat | undefined;
  if (!f) {
    f = new Intl.RelativeTimeFormat(locale(), { numeric: "auto", style: "short" });
    cache.set(key, f);
  }
  const abs = Math.abs(secs);
  if (abs < 45) return f.format(0, "second");
  if (abs < 3600) return f.format(Math.round(secs / 60), "minute");
  if (abs < 86400) return f.format(Math.round(secs / 3600), "hour");
  return f.format(Math.round(secs / 86400), "day");
}

const MINOR_UNITS: Record<string, number> = { PKR: 100, AED: 100, SAR: 100, USD: 100 };

/** An amount in minor units (paisa, fils, halala, cents), e.g. "Rs 1,500" or "AED 35". */
export function money(minor: number, currency: string): string {
  const major = minor / (MINOR_UNITS[currency] ?? 100);
  return new Intl.NumberFormat(locale(), {
    style: "currency",
    currency,
    currencyDisplay: "narrowSymbol",
    maximumFractionDigits: Number.isInteger(major) ? 0 : 2,
  }).format(major);
}
