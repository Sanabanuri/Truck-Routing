export type LngLat = [number, number];

export interface Place {
  name: string;
  region: string;
  lat: number;
  lon: number;
}

export interface Weather {
  time: string;
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  code: number;
  summary: string;
}

export type RiskKey = "low" | "moderate" | "high" | "severe" | "no_travel";

export interface CheckpointRisk {
  level: number;
  key: RiskKey;
  label: string;
  wind: number;
  rain: number;
  snow: number;
  drivers: Array<"wind" | "rain" | "snow">;
  load_adjusted: boolean;
}

export interface Checkpoint {
  index: number;
  mile: number;
  lon: number;
  lat: number;
  eta: string;
  hours_from_departure: number;
  weather: Weather | null;
  risk: CheckpointRisk | null;
}

export interface Stop {
  kind: "break" | "rest";
  mile: number;
  lon: number;
  lat: number;
  arrive: string;
  depart: string;
  hours: number;
}

export interface RouteSummary {
  miles_by_level: Record<RiskKey, number>;
  avg_risk: number | null;
  max_level: number | null;
  unknown_mi: number;
  checkpoint_count: number;
}

export interface Route {
  id: string;
  name: string;
  roads: string[];
  synthetic: boolean;
  distance_mi: number;
  driving_hours: number;
  duration_hours: number;
  departure: string;
  arrival: string;
  geometry: LngLat[];
  corridor: LngLat[];
  segments: GeoJSON.FeatureCollection<GeoJSON.LineString, { level: number; from_mi: number; to_mi: number }>;
  checkpoints: Checkpoint[];
  stops: Stop[];
  track: Array<[number, number, number]>;
  summary: RouteSummary;
}

export interface Recommendation {
  route_id: string | null;
  status: "ok" | "no_safe_route" | "no_routes";
  headline: string;
  ranking: string[];
  why_not: Record<string, string>;
}

export interface PlanRequest {
  origin: { lat: number; lon: number; label: string };
  destination: { lat: number; lon: number; label: string };
  departure: string;
  load_lb: number;
  interval_mi: 10 | 25 | 50;
  hos: boolean;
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
  miles_by_level: Record<RiskKey, number>;
  complete: boolean;
}

export interface Plan {
  request: { departure: string; load_lb: number; interval_mi: number; hos: boolean };
  routes: Route[];
  recommendation: Recommendation;
  departure_options: DepartureOption[];
}

export interface Heatmap {
  start: string;
  hours: number;
  spacing_deg: number;
  points: Array<{ lon: number; lat: number; v: number[] }>;
}
