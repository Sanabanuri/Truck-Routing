import i18n from "../i18n";
import type { BandFactor, Bands, Checkpoint, Factor, Recommendation, Weather } from "../types";
import { duration, km, num } from "./format";

/** Factors in display order (matches the backend's FACTORS). */
export const FACTORS: Factor[] = ["wind", "rain", "snow", "visibility", "heat", "dust", "flood"];
export const BAND_FACTORS: BandFactor[] = ["wind", "gust", "rain", "snow", "visibility", "heat", "dust", "flood"];

export function visibility(m: number): string {
  return m >= 1000 ? km(m / 1000) : i18n.t("units.m", { n: num(m) });
}

/** A reading with its unit, as the factor is scored. */
export function reading(factor: BandFactor, value: number): string {
  switch (factor) {
    case "wind":
    case "gust":
      return i18n.t("units.kmh", { n: num(value) });
    case "rain":
      return i18n.t("units.mmh", { n: num(value, 1) });
    case "snow":
      return i18n.t("units.cmh", { n: num(value, 1) });
    case "visibility":
      return visibility(value);
    case "heat":
      return i18n.t("units.c", { n: num(value) });
    case "dust":
      return i18n.t("units.ugm3", { n: num(value) });
    case "flood":
      return i18n.t("units.mm6h", { n: num(value) });
  }
}

const VALUE: Record<Factor, (w: Weather) => number | null> = {
  wind: (w) => Math.max(w.wind_kmh, w.gust_kmh),
  rain: (w) => w.rain_mm_hr,
  snow: (w) => w.snow_cm_hr,
  visibility: (w) => w.visibility_m,
  heat: (w) => w.temp_c,
  dust: (w) => w.dust_ugm3,
  flood: (w) => w.flood_mm_6h,
};

/** Why a checkpoint has its level, e.g. "Visibility 150 m · Heat 46 °C". */
export function reason(cp: Checkpoint): string {
  const r = cp.risk;
  const w = cp.weather;
  if (!r || !w) return i18n.t("reasons.beyond");
  if (r.level === 0) return weatherSummary(w);
  return r.drivers
    .map((d) => {
      // Fog read from humidity: the model's own visibility can stay at its clear-sky ceiling.
      if (d === "visibility" && (w.visibility_m == null || w.visibility_m >= 1000) && !(w.code === 45 || w.code === 48)) {
        return i18n.t("reasons.fog");
      }
      const v = VALUE[d](w);
      const text = v == null ? i18n.t(`factors.${d}`) : `${i18n.t(`factors.${d}`)} ${reading(d, v)}`;
      return d === "wind" && r.load_adjusted ? `${text} ${i18n.t("reasons.lightVehicle")}` : text;
    })
    .join(" · ");
}

export function weatherSummary(w: Weather): string {
  const key = `wx.${w.code}`;
  return i18n.exists(key) ? i18n.t(key) : w.summary;
}

/** Human ranges for each level of one factor's bands: [low, moderate, high, severe, no travel]. */
export function bandRanges(factor: BandFactor, b: Bands): string[] {
  const f = (v: number) => reading(factor, v);
  const n = (v: number) => num(v, factor === "rain" || factor === "snow" ? 1 : 0);
  const top = b.no_travel;
  if (b.descending) {
    return [
      `> ${f(b.moderate)}`,
      `${n(b.high)}–${f(b.moderate)}`,
      `${n(b.severe)}–${f(b.high)}`,
      top == null ? `≤ ${f(b.severe)}` : `${n(top)}–${f(b.severe)}`,
      top == null ? "—" : `< ${f(top)}`,
    ];
  }
  return [
    `< ${f(b.moderate)}`,
    `${n(b.moderate)}–${f(b.high)}`,
    `${n(b.high)}–${f(b.severe)}`,
    top == null ? `≥ ${f(b.severe)}` : `${n(b.severe)}–${f(top)}`,
    top == null ? "—" : `${b.top_inclusive ? "≥" : ">"} ${f(top)}`,
  ];
}

/** The recommendation's headline in the UI language. */
export function headlineText(h: NonNullable<Recommendation["headline"]>): string {
  const text = i18n.t(`recommendation.headline.${h.kind}`, { km: km(h.km) });
  return h.fastest_of_equal ? `${text} · ${i18n.t("recommendation.headline.fastestOfEqual")}` : text;
}

/** One sentence on why a route lost to the recommended one. */
export function whyNotText(w: Recommendation["why_not"][string]): string {
  switch (w.reason) {
    case "slower":
      return i18n.t("recommendation.why.slower", { value: duration(w.value) });
    case "avg_risk":
      return i18n.t("recommendation.why.avg_risk", { value: num(w.value, 2), best: num(w.best, 2) });
    case "equivalent":
      return i18n.t("recommendation.why.equivalent");
    default:
      return i18n.t(`recommendation.why.${w.reason}`, { value: km(w.value), best: km(w.best) });
  }
}
