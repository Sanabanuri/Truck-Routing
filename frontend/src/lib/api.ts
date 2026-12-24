import type { Heatmap, LngLat, Place, Plan, PlanRequest, RegionCode, RegionProfile } from "../types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {}

function firstMessage(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (typeof b.detail === "string") return b.detail;
  for (const [field, value] of Object.entries(b)) {
    const msg = Array.isArray(value) ? value[0] : typeof value === "object" ? firstMessage(value) : value;
    if (typeof msg === "string") return field === "non_field_errors" ? msg : `${field.replace(/_/g, " ")}: ${msg}`;
  }
  return null;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError("Can't reach the server. Check your connection and try again.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(firstMessage(body) ?? `Request failed (${res.status}).`);
  return body as T;
}

export const api = {
  geocode: (q: string, signal?: AbortSignal) =>
    call<{ results: Place[] }>(`geocode?q=${encodeURIComponent(q)}`, { signal }).then((r) => r.results),
  plan: (req: PlanRequest, signal?: AbortSignal) =>
    call<Plan>("plan", { method: "POST", body: JSON.stringify(req), signal }),
  heatmap: (corridors: LngLat[][], departure: string, gross_weight_t: number, region: RegionCode, signal?: AbortSignal) =>
    call<Heatmap>("heatmap", {
      method: "POST",
      body: JSON.stringify({ corridors, departure, gross_weight_t, region }),
      signal,
    }),
  regions: (signal?: AbortSignal) =>
    call<{ default: RegionCode; profiles: RegionProfile[] }>("regions", { signal }),
  detectRegion: (lat: number, lon: number, signal?: AbortSignal) =>
    call<{ detected: RegionCode }>(`regions?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`, { signal }).then((r) => r.detected),
};
