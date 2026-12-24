import type { IntervalKm, PlanRequest } from "../types";
import { nextHour } from "./format";
import { isRegionCode } from "./regions";

export const DEFAULT_VEHICLE = { gross_weight_t: 40, height_m: 4.2, axle_count: 5, hazmat: false } as const;
const INTERVALS: IntervalKm[] = [10, 25, 50];

/** Trip <-> URL query, so a planned trip can be shared or bookmarked. */
export function tripToQuery(r: PlanRequest): string {
  const p = new URLSearchParams({
    from: `${r.origin.lat.toFixed(5)},${r.origin.lon.toFixed(5)},${r.origin.label}`,
    to: `${r.destination.lat.toFixed(5)},${r.destination.lon.toFixed(5)},${r.destination.label}`,
    depart: r.departure,
    t: String(r.vehicle.gross_weight_t),
    every: String(r.interval_km),
    rest: r.rest_stops ? "1" : "0",
  });
  if (r.vehicle.height_m != null) p.set("h", String(r.vehicle.height_m));
  if (r.vehicle.axle_count != null) p.set("ax", String(r.vehicle.axle_count));
  if (r.vehicle.hazmat) p.set("hz", "1");
  if (r.region) p.set("region", r.region);
  return `?${p.toString()}`;
}

const MAX_LABEL = 200; // the API's limit

function place(v: string | null) {
  if (!v) return null;
  const [lat, lon, ...rest] = v.split(",");
  const la = Number(lat);
  const lo = Number(lon);
  if (!Number.isFinite(la) || !Number.isFinite(lo) || Math.abs(la) > 90 || Math.abs(lo) > 180) return null;
  const label = rest.join(",").trim().slice(0, MAX_LABEL);
  return { lat: la, lon: lo, label: label || `${la.toFixed(3)}, ${lo.toFixed(3)}` };
}

/** A number from the query within [min, max], else undefined. */
function bounded(v: string | null, min: number, max: number): number | undefined {
  if (v == null || v.trim() === "") return undefined;
  const n = Number(v);
  return Number.isFinite(n) && n >= min && n <= max ? n : undefined;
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
  const height = bounded(p.get("h"), 1.5, 5.5);
  const axles = bounded(p.get("ax"), 2, 12);
  const region = p.get("region");
  return {
    origin,
    destination,
    departure: departure.toISOString(),
    vehicle: {
      gross_weight_t: bounded(p.get("t"), 1, 100) ?? DEFAULT_VEHICLE.gross_weight_t,
      ...(height != null && { height_m: height }),
      ...(axles != null && Number.isInteger(axles) && { axle_count: axles }),
      hazmat: p.get("hz") === "1",
    },
    interval_km: INTERVALS.find((i) => i === every) ?? 25,
    rest_stops: p.get("rest") !== "0",
    ...(isRegionCode(region) && { region }),
  };
}
