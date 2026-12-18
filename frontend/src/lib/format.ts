import type { RiskKey } from "../types";

export const RISK: Record<RiskKey, { label: string; color: string; level: number }> = {
  low: { label: "Low", color: "#4f9a6c", level: 0 },
  moderate: { label: "Moderate", color: "#d9a92b", level: 1 },
  high: { label: "High", color: "#dc7428", level: 2 },
  severe: { label: "Severe", color: "#c2382c", level: 3 },
  no_travel: { label: "No Travel", color: "#5a1d3c", level: 4 },
};

export const RISK_KEYS: RiskKey[] = ["low", "moderate", "high", "severe", "no_travel"];
export const LEVEL_COLORS = RISK_KEYS.map((k) => RISK[k].color);
export const UNKNOWN_COLOR = "#a6a39a";

export function levelColor(level: number | null | undefined): string {
  return level == null || level < 0 ? UNKNOWN_COLOR : LEVEL_COLORS[level];
}

export function duration(hours: number): string {
  const total = Math.round(hours * 60);
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m.toString().padStart(2, "0")} m`;
}

export function miles(n: number): string {
  return `${Math.round(n).toLocaleString()} mi`;
}

const dayTime = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

export function when(iso: string | Date): string {
  return dayTime.format(typeof iso === "string" ? new Date(iso) : iso);
}

export function clock(iso: string | Date): string {
  return time.format(typeof iso === "string" ? new Date(iso) : iso);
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
