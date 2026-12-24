import type { RouteBorder, RouteClosure, RouteTimeWindow } from "./lib/fleet";
export type LngLat = [number, number];

export interface Place {
  name: string;
  region: string;
  lat: number;
  lon: number;
}

export interface Weather {
  time: string;
  wind_kmh: number;
  gust_kmh: number;
  rain_mm_hr: number;
  snow_cm_hr: number;
  temp_c: number | null;
  visibility_m: number | null;
  dust_ugm3: number | null;
  flood_mm_6h: number;
  code: number;
  summary: string;
}

export type RiskKey = "low" | "moderate" | "high" | "severe" | "no_travel";
export type Factor = "wind" | "rain" | "snow" | "visibility" | "heat" | "dust" | "flood";
export type RegionCode = "pk" | "ae" | "sa" | "intl";

export interface CheckpointRisk {
  level: number;
  key: RiskKey;
  label: string;
  factors: Record<Factor, number>;
  drivers: Factor[];
  load_adjusted: boolean;
}

export interface Checkpoint {
  index: number;
  km: number;
  lon: number;
  lat: number;
  eta: string;
  tz: string;
  hours_from_departure: number;
  weather: Weather | null;
  risk: CheckpointRisk | null;
  /** How sure the forecast is here (two weather models compared); null when there is no second model. */
  confidence?: Confidence | null;
}

export type Confidence = "high" | "medium" | "low";

export interface Stop {
  kind: "break" | "rest";
  km: number;
  lon: number;
  lat: number;
  arrive: string;
  depart: string;
  hours: number;
  tz: string;
}

export interface RouteSummary {
  km_by_level: Record<RiskKey, number>;
  hazard_km: Partial<Record<Factor, number>>;
  avg_risk: number | null;
  max_level: number | null;
  unknown_km: number;
  checkpoint_count: number;
  /** Closures and restrictions in force when the truck gets there. */
  closures?: RouteClosure[];
  /** The route passes a road closure: ranked last whatever the weather. */
  closed?: boolean;
  /** City truck bans in force while the truck is inside the city. */
  time_windows?: RouteTimeWindow[];
  /** Border crossings, with the wait expected at the hour the truck arrives (already in the ETAs). */
  borders?: RouteBorder[];
  border_wait_min?: number;
  confidence?: Confidence | null;
}

export interface Route {
  id: string;
  name: string;
  roads: string[];
  synthetic: boolean;
  provider: string;
  truck_aware: boolean;
  distance_km: number;
  driving_hours: number;
  duration_hours: number;
  departure: string;
  arrival: string;
  origin_tz: string;
  destination_tz: string;
  geometry: LngLat[];
  corridor: LngLat[];
  segments: GeoJSON.FeatureCollection<GeoJSON.LineString, { level: number; from_km: number; to_km: number }>;
  checkpoints: Checkpoint[];
  stops: Stop[];
  track: Array<[number, number, number]>;
  summary: RouteSummary;
}

export type WhyNotReason = "closed" | "no_travel" | "severe" | "high" | "avg_risk" | "slower" | "equivalent";

export interface Recommendation {
  route_id: string | null;
  status: "ok" | "no_safe_route" | "no_routes";
  headline: {
    kind: "clear" | "high_only" | "least_severe" | "no_safe_route" | "closed"; km: number; fastest_of_equal: boolean } | null;
  ranking: string[];
  why_not: Record<string, { reason: WhyNotReason; value: number; best: number }>;
}

export interface Vehicle {
  gross_weight_t: number;
  height_m?: number;
  axle_count?: number;
  hazmat: boolean;
}

export type IntervalKm = 10 | 25 | 50;

export interface PlanRequest {
  origin: { lat: number; lon: number; label: string };
  destination: { lat: number; lon: number; label: string };
  departure: string;
  vehicle: Vehicle;
  interval_km: IntervalKm;
  rest_stops: boolean;
  /** Omitted: the server detects it from the origin. */
  region?: RegionCode;
}

export interface DepartureOption {
  offset_hours: number;
  departure: string;
  route_id: string;
  route_name: string;
  safe: boolean;
  arrival: string;
  duration_hours: number;
  max_level: number | null;
  km_by_level: Record<RiskKey, number>;
  avg_risk: number | null;
  complete: boolean;
}

export interface BestDeparture extends DepartureOption {
  improves_on_now: boolean;
}

export interface Bands {
  moderate: number;
  high: number;
  severe: number;
  no_travel: number | null;
  top_inclusive: boolean;
  descending: boolean;
}

export type BandFactor = Factor | "gust";

export interface RestPolicy {
  code: "fmcsa" | "eu561";
  break_after_h: number;
  break_h: number;
  shift_driving_h: number;
  rest_h: number;
}

export interface RegionProfile {
  code: RegionCode;
  name: string;
  countries: string[];
  timezone: string;
  truck_max_kmh: number;
  rest: RestPolicy;
  factors: Record<BandFactor, Bands>;
  load_rules: Array<{ at: RiskKey; raise_to: RiskKey; max_gross_t: number | null; min_gross_t: number | null }>;
}

export interface Plan {
  request: {
    departure: string;
    vehicle: Vehicle;
    interval_km: IntervalKm;
    rest_stops: boolean;
    region: RegionCode;
  };
  region: RegionProfile;
  routes: Route[];
  recommendation: Recommendation;
  departure_options: DepartureOption[];
  best_departure: BestDeparture | null;
}

export interface Heatmap {
  start: string;
  hours: number;
  spacing_deg: number;
  region: RegionCode;
  points: Array<{ lon: number; lat: number; v: number[] }>;
}

/** A road closure in force now or soon, as GET /api/closures returns it. */
export type RouteStopKind = "fuel" | "rest_area" | "weighbridge";

export interface RouteStop {
  kind: RouteStopKind;
  name: string;
  lat: number;
  lon: number;
  truck_ok: boolean | null;
  km: number;
  off_road_km: number;
}

export interface RouteStops {
  stops: RouteStop[];
  counts: Record<RouteStopKind, number>;
  /** Null when the source capped its answer: missing stations would make up a gap. */
  longest_without_fuel_km: number | null;
  complete: boolean;
  route_km: number;
}

export interface MapClosure {
  id: string;
  kind: "closed" | "restricted" | "incident";
  name: string;
  road: string;
  note: string;
  until: string | null;
  lat: number;
  lon: number;
  radius_km: number;
  starts_at: string;
}
