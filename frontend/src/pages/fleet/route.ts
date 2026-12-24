/** Route values shared by the fleet pages, and links into the planner. */
import type { FleetVehicle, Point } from "../../lib/fleet";
import { nextHour } from "../../lib/format";
import { tripToQuery } from "../../lib/share";
import type { IntervalKm, Place, PlanRequest, RegionCode } from "../../types";

export const INTERVALS: IntervalKm[] = [10, 25, 50];

export function toPlace(p: Point | null | undefined): Place | null {
  if (!p) return null;
  const [name, ...rest] = p.label.split(",");
  return { name: name.trim(), region: rest.join(",").trim(), lat: p.lat, lon: p.lon };
}

export function toPoint(p: Place): Point {
  return { lat: p.lat, lon: p.lon, label: [p.name, p.region].filter(Boolean).join(", ") };
}

export interface RouteState {
  origin: Place | null;
  destination: Place | null;
  region: RegionCode | "";
  interval_km: IntervalKm;
  rest_stops: boolean;
}

/** A planner URL for a route, with the fleet vehicle's dimensions when known. */
export function plannerLink(
  route: { origin: Point; destination: Point; region: RegionCode | ""; interval_km: IntervalKm; rest_stops: boolean },
  vehicle: FleetVehicle | null | undefined,
  departure?: string,
): string {
  const dep = departure && new Date(departure).getTime() > Date.now() ? departure : nextHour().toISOString();
  const req: PlanRequest = {
    origin: route.origin,
    destination: route.destination,
    departure: dep,
    vehicle: {
      gross_weight_t: vehicle?.gross_weight_t ?? 40,
      ...(vehicle?.height_m != null && { height_m: vehicle.height_m }),
      ...(vehicle?.axle_count != null && { axle_count: vehicle.axle_count }),
      hazmat: vehicle?.hazmat ?? false,
    },
    interval_km: route.interval_km,
    rest_stops: route.rest_stops,
    ...(route.region && { region: route.region }),
  };
  return `/${tripToQuery(req)}${vehicle ? `&vehicle=${encodeURIComponent(vehicle.id)}` : ""}`;
}
