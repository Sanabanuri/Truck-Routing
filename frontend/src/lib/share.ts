import type { PlanRequest } from "../types";
import { nextHour } from "./format";

/** Trip <-> URL query, so a planned trip can be shared or bookmarked. */
export function tripToQuery(r: PlanRequest): string {
  const p = new URLSearchParams({
    from: `${r.origin.lat.toFixed(5)},${r.origin.lon.toFixed(5)},${r.origin.label}`,
    to: `${r.destination.lat.toFixed(5)},${r.destination.lon.toFixed(5)},${r.destination.label}`,
    depart: r.departure,
    load: String(r.load_lb),
    every: String(r.interval_mi),
    rest: r.hos ? "1" : "0",
  });
  return `?${p.toString()}`;
}

function place(v: string | null) {
  if (!v) return null;
  const [lat, lon, ...rest] = v.split(",");
  const la = Number(lat);
  const lo = Number(lon);
  if (!Number.isFinite(la) || !Number.isFinite(lo)) return null;
  return { lat: la, lon: lo, label: rest.join(",").trim() || `${la.toFixed(3)}, ${lo.toFixed(3)}` };
}

export function tripFromQuery(search: string): PlanRequest | null {
  const p = new URLSearchParams(search);
  const origin = place(p.get("from"));
  const destination = place(p.get("to"));
  if (!origin || !destination) return null;
  // An old link's departure may be in the past: fall back to the next hour.
  const dep = new Date(p.get("depart") ?? "");
  const departure = Number.isNaN(dep.getTime()) || dep.getTime() < Date.now() ? nextHour() : dep;
  const every = Number(p.get("every"));
  const load = Number(p.get("load"));
  return {
    origin,
    destination,
    departure: departure.toISOString(),
    load_lb: Number.isFinite(load) && load >= 0 ? load : 38000,
    interval_mi: every === 10 || every === 50 ? every : 25,
    hos: p.get("rest") !== "0",
  };
}
