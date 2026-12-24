import type { Checkpoint, Route } from "../types";

export function checkpoint(over: Partial<Checkpoint> = {}): Checkpoint {
  return {
    index: 0,
    km: 0,
    lon: 74.3,
    lat: 31.5,
    eta: "2026-12-24T22:00:00Z",
    tz: "Asia/Karachi",
    hours_from_departure: 0,
    weather: {
      time: "2026-12-24T22:00:00Z",
      wind_kmh: 8,
      gust_kmh: 12,
      rain_mm_hr: 0,
      snow_cm_hr: 0,
      temp_c: 7,
      visibility_m: 24_140,
      dust_ugm3: 20,
      flood_mm_6h: 0,
      code: 0,
      summary: "Clear sky",
    },
    risk: {
      level: 0,
      key: "low",
      label: "Low",
      factors: { wind: 0, rain: 0, snow: 0, visibility: 0, heat: 0, dust: 0, flood: 0 },
      drivers: [],
      load_adjusted: false,
    },
    confidence: "high",
    ...over,
  };
}

export function route(over: Partial<Route> = {}, summary: Partial<Route["summary"]> = {}): Route {
  return {
    id: "a",
    name: "A",
    roads: ["M-2"],
    synthetic: false,
    provider: "valhalla",
    truck_aware: true,
    distance_km: 375,
    driving_hours: 4.5,
    duration_hours: 5,
    departure: "2026-12-24T22:00:00Z",
    arrival: "2026-12-25T03:00:00Z",
    origin_tz: "Asia/Karachi",
    destination_tz: "Asia/Karachi",
    geometry: [
      [74.3, 31.5],
      [73.0, 33.7],
    ],
    corridor: [],
    segments: { type: "FeatureCollection", features: [] },
    checkpoints: [checkpoint()],
    stops: [],
    track: [],
    ...over,
    summary: {
      km_by_level: { low: 375, moderate: 0, high: 0, severe: 0, no_travel: 0 },
      hazard_km: {},
      avg_risk: 0,
      max_level: 0,
      unknown_km: 0,
      checkpoint_count: 1,
      ...summary,
    },
  };
}
