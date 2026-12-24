import i18n from "../i18n";
import type { Heatmap, LngLat, MapClosure, Place, Plan, PlanRequest, RegionCode, RegionProfile, RouteStops } from "../types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/** A failed API call. `fields` maps a form field to its first error, for inline messages. */
export class ApiError extends Error {
  readonly status: number;
  readonly fields: Record<string, string>;
  /** "plan_limit" when the company's plan doesn't allow the request (HTTP 402). */
  readonly code: string;

  constructor(message: string, status = 0, fields: Record<string, string> = {}, code = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fields = fields;
    this.code = code;
  }
}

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

function fieldErrors(body: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!body || typeof body !== "object") return out;
  for (const [field, value] of Object.entries(body as Record<string, unknown>)) {
    if (field === "detail" || PLAN_LIMIT_KEYS.has(field)) continue;
    const first = Array.isArray(value) ? value[0] : value;
    if (typeof first === "string") out[field] = first;
    else if (first && typeof first === "object") {
      // Nested serializer (e.g. origin.lat): report it on the parent field.
      const nested = firstMessage(first);
      if (nested) out[field] = nested;
    }
  }
  return out;
}

const PLAN_LIMIT_KEYS = new Set(["code", "limit", "feature", "plan"]);

/** A 402 from the plan rules, in the reader's language: what the plan doesn't allow, and where to change it. */
function planLimitMessage(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (b.code !== "plan_limit") return null;
  const what =
    typeof b.limit === "string" && b.limit
      ? i18n.t(`billing.limitReached.${b.limit}`, { defaultValue: "" })
      : typeof b.feature === "string" && b.feature
        ? i18n.t("billing.notOnPlan", { feature: i18n.t(`billing.feature.${b.feature}`, { defaultValue: b.feature }) })
        : "";
  return `${what || i18n.t("billing.planLimit")} ${i18n.t("billing.upgradeHint")}`;
}

/** Generic, translated wording for failures whose server text isn't meant for people. */
function statusMessage(status: number): string {
  if (status === 401 || status === 403) return i18n.t("errors.forbidden");
  if (status === 404) return i18n.t("errors.notFound");
  if (status === 429) return i18n.t("errors.tooMany");
  if (status >= 500) return i18n.t("errors.server");
  return i18n.t("errors.generic");
}

/** The CSRF token Django set (plain name in development, __Host- prefixed in production). */
export function csrfToken(): string | null {
  const m = document.cookie.match(/(?:^|;\s*)(?:__Host-)?lc_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

/** Full URL of an API path, for links the browser follows itself (downloads). */
export function apiUrl(path: string): string {
  return `${BASE}/api/${path}`;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  if (!SAFE_METHODS.has(method)) {
    const token = csrfToken();
    if (token) headers.set("X-CSRFToken", token);
  }
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/${path}`, { ...init, method, headers, credentials: "same-origin" });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(i18n.t("errors.offline"));
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const limit = res.status === 402 ? planLimitMessage(body) : null;
    if (limit) throw new ApiError(limit, 402, {}, "plan_limit");
    // Our API explains most failures itself; these statuses get translated wording instead.
    const message = [401, 404, 429].includes(res.status) ? null : firstMessage(body);
    throw new ApiError(message ?? statusMessage(res.status), res.status, fieldErrors(body));
  }
  return body as T;
}

export const json = (body: unknown) => JSON.stringify(body);

export const api = {
  geocode: (q: string, signal?: AbortSignal) =>
    request<{ results: Place[] }>(`geocode?q=${encodeURIComponent(q)}`, { signal }).then((r) => r.results),
  plan: (req: PlanRequest, signal?: AbortSignal) => request<Plan>("plan", { method: "POST", body: json(req), signal }),
  heatmap: (corridors: LngLat[][], departure: string, gross_weight_t: number, region: RegionCode, signal?: AbortSignal) =>
    request<Heatmap>("heatmap", {
      method: "POST",
      body: json({ corridors, departure, gross_weight_t, region }),
      signal,
    }),
  /** Road closures in force now or in the next two days, for the maps. */
  stops: (line: LngLat[], signal?: AbortSignal) =>
    request<RouteStops>("stops", { method: "POST", body: json({ line }), signal }),
  closures: (signal?: AbortSignal) => request<{ results: MapClosure[] }>("closures", { signal }).then((r) => r.results),
  regions: (signal?: AbortSignal) =>
    request<{ default: RegionCode; profiles: RegionProfile[] }>("regions", { signal }),
  detectRegion: (lat: number, lon: number, signal?: AbortSignal) =>
    request<{ detected: RegionCode }>(`regions?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`, { signal }).then(
      (r) => r.detected,
    ),
};
