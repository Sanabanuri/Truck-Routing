import type { IntervalKm, RegionCode } from "../types";
import { apiUrl, json, request } from "./api";

export type Role = "owner" | "dispatcher" | "safety" | "driver" | "viewer";
export const ROLES: Role[] = ["owner", "dispatcher", "safety", "viewer", "driver"];

export type Perm =
  | "org.manage"
  | "members.view"
  | "members.manage"
  | "vehicles.view"
  | "drivers.view"
  | "fleet.manage"
  | "trips.view_all"
  | "trips.view_own"
  | "trips.manage"
  | "trips.drive"
  | "trips.approve"
  | "audit.view"
  | "reports.view"
  | "billing.manage";

/** What a plan switches on, beyond planning trips. */
export type Feature = "alerts" | "driver_app" | "whatsapp" | "approvals" | "reports" | "audit" | "api";
export const FEATURES: Feature[] = ["alerts", "driver_app", "whatsapp", "approvals", "reports", "audit", "api"];
export type PlanCode = "free" | "starter" | "business" | "enterprise";
export type LimitKind = "vehicles" | "members" | "trip_plans";
export const LIMITS: LimitKind[] = ["vehicles", "trip_plans", "members"];
/** trial: on its free trial. grace: a payment is late, the plan still works. expired: back on Free. */
export type PlanState = "trial" | "active" | "grace" | "expired";
export type Currency = "PKR" | "AED" | "SAR" | "USD";

export interface PlanPrice {
  currency: Currency;
  unit_amount: number | null; // per truck per month, minor units
  quantity: number; // trucks billed
  amount: number | null;
}

export interface PlanInfo {
  code: PlanCode;
  name: string;
  limits: Record<LimitKind, number | null>;
  features: Feature[];
  self_serve: boolean;
  price: PlanPrice | null;
}

export interface Invoice {
  number: string;
  plan: PlanCode;
  quantity: number;
  unit_amount: number;
  amount: number;
  currency: Currency;
  period_start: string;
  period_end: string;
  status: "open" | "paid" | "void";
  gateway: string;
  created_at: string;
  paid_at: string | null;
}

export interface Billing {
  subscription: {
    plan: PlanCode;
    effective_plan: PlanCode;
    status: "trialing" | "active" | "cancelled";
    state: PlanState;
    trial_ends_at: string | null;
    current_period_end: string | null;
  };
  currency: Currency;
  usage: Record<LimitKind, { used: number; limit: number | null }>;
  features: Feature[];
  plans: PlanInfo[];
  gateways: Array<{ code: string; name: string }>;
  invoices: Invoice[];
}

export interface CheckoutResult {
  invoice: Invoice;
  checkout: { kind: "redirect" | "instructions" | "sandbox"; url: string; instructions: string };
}

export interface User {
  id: number;
  email: string;
  full_name: string;
}

/** Trips whose risk ahead reaches this level need a safety approval. 0: off. */
export type ApprovalFrom = 0 | 2 | 3;
export const APPROVAL_FROM: ApprovalFrom[] = [0, 2, 3];

export interface Organization {
  id: string;
  name: string;
  region: RegionCode;
  approval_from: ApprovalFrom;
  created_at: string;
}

export interface MembershipSummary {
  id: number;
  organization: Organization;
  role: Role;
  permissions: Perm[];
  plan: { code: PlanCode; state: PlanState; trial_ends_at: string | null };
  features: Feature[];
}

export interface Member {
  id: number;
  user: User;
  role: Role;
  created_at: string;
  is_you: boolean;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  invited_by: string | null;
  created_at: string;
  expires_at: string;
  sent_at: string | null;
  expired: boolean;
}

export type VehicleKind = "rigid" | "articulated" | "tanker" | "light";
export const VEHICLE_KINDS: VehicleKind[] = ["rigid", "articulated", "tanker", "light"];

export interface FleetVehicle {
  id: string;
  name: string;
  registration: string;
  kind: VehicleKind;
  gross_weight_t: number;
  axle_load_t: number | null;
  height_m: number | null;
  width_m: number | null;
  length_m: number | null;
  axle_count: number | null;
  hazmat: boolean;
  is_active: boolean;
}

export type DriverLanguage = "ur" | "en" | "ar";
export const DRIVER_LANGUAGES: DriverLanguage[] = ["ur", "en", "ar"];

export interface Driver {
  id: string;
  name: string;
  phone: string;
  language: DriverLanguage;
  /** When the driver agreed to WhatsApp messages; null without consent. */
  whatsapp_opt_in_at: string | null;
  membership: number | null;
  member_email: string | null;
  is_active: boolean;
}

export interface Point {
  lat: number;
  lon: number;
  label: string;
}

interface RouteInputs {
  origin: Point;
  destination: Point;
  region: RegionCode | "";
  interval_km: IntervalKm;
  rest_stops: boolean;
}

export interface Template extends RouteInputs {
  id: string;
  name: string;
  vehicle: string | null;
  vehicle_name: string | null;
}

export type TripStatus = "planned" | "in_progress" | "completed" | "cancelled";
export const TRIP_STATUSES: TripStatus[] = ["planned", "in_progress", "completed", "cancelled"];
/** Mirrors fleet.models.Trip.TRANSITIONS. */
export const NEXT_STATUS: Record<TripStatus, TripStatus[]> = {
  planned: ["in_progress", "cancelled"],
  in_progress: ["completed", "cancelled"],
  completed: [],
  cancelled: ["planned"],
};

export interface TripSummary {
  status: "ok" | "no_safe_route" | "no_routes";
  region: RegionCode;
  route: {
    name: string;
    roads: string[];
    distance_km: number;
    duration_hours: number;
    arrival: string;
    origin_tz: string;
    max_level: number;
    km_by_level: Record<string, number>;
    truck_aware: boolean;
    /** Closures and restrictions on the chosen route (absent on summaries from before Phase 4). */
    closures?: RouteClosure[];
  } | null;
  best_departure: { departure: string; improves_on_now: boolean } | null;
  /** The worst conditions still ahead of the truck (absent on summaries from before monitoring). */
  watch?: TripWatch | null;
}

export interface TripWatch {
  level: number;
  km: number | null;
  lat?: number | null;
  lon?: number | null;
  eta: string | null;
  tz: string | null;
  factors: string[];
}

export interface Trip extends RouteInputs {
  id: string;
  reference: string;
  departure: string;
  vehicle: string;
  vehicle_name: string;
  vehicle_registration: string;
  driver: string | null;
  driver_name: string | null;
  status: TripStatus;
  summary: TripSummary | null;
  planned_at: string | null;
  approval: TripApproval;
  approval_level: number | null;
  approval_by_name: string | null;
  approval_at: string | null;
  approval_note: string;
  created_by_name: string | null;
  created_at: string;
}

export type TripApproval = "" | "pending" | "approved" | "rejected";

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export type TripInput = RouteInputs & {
  reference?: string;
  departure: string;
  vehicle: string;
  driver?: string | null;
};
export type TemplateInput = RouteInputs & { name: string; vehicle: string | null };
export type VehicleInput = Omit<FleetVehicle, "id">;
export type DriverInput = Omit<Driver, "id" | "member_email" | "whatsapp_opt_in_at"> & { whatsapp_opt_in?: boolean };

const org = (id: string) => `orgs/${id}`;

function crud<T, I>(path: string) {
  return {
    list: (orgId: string, query = "", signal?: AbortSignal) =>
      request<T[]>(`${org(orgId)}/${path}${query}`, { signal }),
    create: (orgId: string, body: I) => request<T>(`${org(orgId)}/${path}`, { method: "POST", body: json(body) }),
    update: (orgId: string, id: string, body: Partial<I>) =>
      request<T>(`${org(orgId)}/${path}/${id}`, { method: "PATCH", body: json(body) }),
    remove: (orgId: string, id: string) => request<void>(`${org(orgId)}/${path}/${id}`, { method: "DELETE" }),
  };
}

export const fleetApi = {
  me: () => request<{ user: User | null; memberships: MembershipSummary[] }>("me"),
  updateMe: (body: { full_name: string }) =>
    request<{ user: User; memberships: MembershipSummary[] }>("me", { method: "PATCH", body: json(body) }),

  createOrg: (body: { name: string; region: RegionCode }) =>
    request<MembershipSummary>("orgs", { method: "POST", body: json(body) }),
  updateOrg: (id: string, body: Partial<{ name: string; region: RegionCode; approval_from: ApprovalFrom }>) =>
    request<MembershipSummary>(org(id), { method: "PATCH", body: json(body) }),
  deleteOrg: (id: string, confirm: string) =>
    request<void>(`${org(id)}/delete`, { method: "POST", body: json({ confirm }) }),
  leaveOrg: (id: string) => request<void>(`${org(id)}/leave`, { method: "POST" }),

  members: (id: string) => request<Member[]>(`${org(id)}/members`),
  setRole: (id: string, memberId: number, role: Role) =>
    request<Member>(`${org(id)}/members/${memberId}`, { method: "PATCH", body: json({ role }) }),
  removeMember: (id: string, memberId: number) => request<void>(`${org(id)}/members/${memberId}`, { method: "DELETE" }),

  invitations: (id: string) => request<Invitation[]>(`${org(id)}/invitations`),
  invite: (id: string, body: { email: string; role: Role }) =>
    request<Invitation>(`${org(id)}/invitations`, { method: "POST", body: json(body) }),
  resendInvite: (id: string, invId: string) =>
    request<Invitation>(`${org(id)}/invitations/${invId}/resend`, { method: "POST" }),
  revokeInvite: (id: string, invId: string) => request<void>(`${org(id)}/invitations/${invId}`, { method: "DELETE" }),
  previewInvite: (token: string) =>
    request<{ organization: string; role: Role; email: string; invited_by: string | null; expires_at: string }>(
      "invitations/preview",
      { method: "POST", body: json({ token }) },
    ),
  acceptInvite: (token: string) =>
    request<MembershipSummary>("invitations/accept", { method: "POST", body: json({ token }) }),

  vehicles: crud<FleetVehicle, VehicleInput>("vehicles"),
  drivers: crud<Driver, DriverInput>("drivers"),
  templates: crud<Template, TemplateInput>("templates"),
  trips: {
    ...crud<Trip, TripInput & { status?: TripStatus }>("trips"),
    page: (orgId: string, query: string, signal?: AbortSignal) =>
      request<Page<Trip>>(`${org(orgId)}/trips${query}`, { signal }),
    plan: (orgId: string, id: string) =>
      request<{ trip: Trip; plan: unknown }>(`${org(orgId)}/trips/${id}/plan`, { method: "POST" }),
    /** A driver starting or finishing their own trip. */
    progress: (orgId: string, id: string, status: "in_progress" | "completed") =>
      request<Trip>(`${org(orgId)}/trips/${id}/progress`, { method: "POST", body: json({ status }) }),
    alerts: (orgId: string, id: string, signal?: AbortSignal) =>
      request<TripAlert[]>(`${org(orgId)}/trips/${id}/alerts`, { signal }),
    /** A safety officer's or owner's decision on a high-risk trip. */
    decide: (orgId: string, id: string, decision: "approve" | "reject", note: string) =>
      request<Trip>(`${org(orgId)}/trips/${id}/approval`, { method: "POST", body: json({ decision, note }) }),
    /** A driver telling the team about something on the road. */
    report: (orgId: string, id: string, body: RoadReportInput) =>
      request<RoadReport>(`${org(orgId)}/trips/${id}/report`, { method: "POST", body: json(body) }),
  },
  apiKeys: {
    list: (orgId: string) => request<ApiKey[]>(`${org(orgId)}/api-keys`),
    create: (orgId: string, body: { name: string; access: ApiKeyAccess }) =>
      request<ApiKey & { key: string }>(`${org(orgId)}/api-keys`, { method: "POST", body: json(body) }),
    revoke: (orgId: string, id: string) => request<void>(`${org(orgId)}/api-keys/${id}`, { method: "DELETE" }),
  },
  webhooks: {
    list: (orgId: string) => request<Webhook[]>(`${org(orgId)}/webhooks`),
    create: (orgId: string, body: { url: string; events: WebhookEvent[] }) =>
      request<Webhook & { secret: string }>(`${org(orgId)}/webhooks`, { method: "POST", body: json(body) }),
    update: (orgId: string, id: string, body: Partial<Pick<Webhook, "url" | "events" | "is_active">>) =>
      request<Webhook>(`${org(orgId)}/webhooks/${id}`, { method: "PATCH", body: json(body) }),
    remove: (orgId: string, id: string) => request<void>(`${org(orgId)}/webhooks/${id}`, { method: "DELETE" }),
    rotate: (orgId: string, id: string) =>
      request<Webhook & { secret: string }>(`${org(orgId)}/webhooks/${id}/rotate`, { method: "POST" }),
    test: (orgId: string, id: string) =>
      request<{ ok: boolean; status: string }>(`${org(orgId)}/webhooks/${id}/test`, { method: "POST" }),
  },
  roadReports: {
    resolve: (orgId: string, id: string) =>
      request<RoadReport>(`${org(orgId)}/road-reports/${id}/resolve`, { method: "POST" }),
  },

  billing: {
    get: (orgId: string, signal?: AbortSignal) => request<Billing>(`${org(orgId)}/billing`, { signal }),
    checkout: (orgId: string, plan: PlanCode, gateway: string) =>
      request<CheckoutResult>(`${org(orgId)}/billing/checkout`, { method: "POST", body: json({ plan, gateway }) }),
    sandboxPay: (orgId: string, number: string) =>
      request<{ result: string; invoice: Invoice }>(
        `${org(orgId)}/billing/invoices/${encodeURIComponent(number)}/sandbox-pay`,
        { method: "POST" },
      ),
    cancel: (orgId: string) => request<void>(`${org(orgId)}/billing/cancel`, { method: "POST" }),
  },
  exportUrl: (orgId: string) => apiUrl(`${org(orgId)}/export`),
  overview: (orgId: string, tz: string, signal?: AbortSignal) =>
    request<Overview>(`${org(orgId)}/overview?tz=${encodeURIComponent(tz)}`, { signal }),
  activity: (orgId: string, query: string, signal?: AbortSignal) =>
    request<Page<AuditEvent>>(`${org(orgId)}/activity${query}`, { signal }),
  reports: {
    summary: (orgId: string, query: string, signal?: AbortSignal) =>
      request<ReportSummary>(`${org(orgId)}/reports/summary${query}`, { signal }),
    /** A same-origin link: the browser downloads it with the session cookie. */
    csvUrl: (orgId: string, query: string) => apiUrl(`${org(orgId)}/reports/trips.csv${query}`),
    pdfUrl: (orgId: string, query: string) => apiUrl(`${org(orgId)}/reports/trips.pdf${query}`),
  },

  alerts: {
    page: (orgId: string, query: string, signal?: AbortSignal) =>
      request<Page<AlertNotification>>(`${org(orgId)}/alerts${query}`, { signal }),
    unreadCount: (orgId: string, signal?: AbortSignal) =>
      request<{ count: number }>(`${org(orgId)}/alerts/unread-count`, { signal }),
    read: (orgId: string, id: number) =>
      request<AlertNotification>(`${org(orgId)}/alerts/${id}/read`, { method: "POST" }),
    readAll: (orgId: string) => request<{ updated: number }>(`${org(orgId)}/alerts/read-all`, { method: "POST" }),
    settings: (orgId: string) => request<AlertSettings>(`${org(orgId)}/alert-settings`),
    saveSettings: (orgId: string, body: Partial<AlertSettings>) =>
      request<AlertSettings>(`${org(orgId)}/alert-settings`, { method: "PATCH", body: json(body) }),
  },
};

export interface TripAlert {
  id: string;
  kind: "risk_rose" | "risk_eased";
  severity: "info" | "warning" | "critical";
  level_from: number;
  level_to: number;
  watch: Partial<TripWatch>;
  created_at: string;
  trip: {
    id: string;
    origin: string;
    destination: string;
    reference: string;
    departure: string;
    status: TripStatus;
  };
}

export interface AlertNotification {
  id: number;
  alert: TripAlert;
  read_at: string | null;
  created_at: string;
}

export interface AlertSettings {
  email: boolean;
  /** Email when the risk reaches this level, 1 (moderate) to 4 (no travel). */
  email_level: number;
  /** Notifications on the devices where this person turned them on. */
  push: boolean;
  /** A morning email with the weather on the next 24 hours of trips. */
  digest: boolean;
}

export interface RouteClosure {
  id: string;
  kind: "closed" | "restricted" | "incident";
  name: string;
  road: string;
  note: string;
  km: number;
  until: string | null;
}

/** A city truck ban the route runs into: when the truck gets inside while it is in force. */
export interface RouteBorder {
  id: string;
  name: string;
  km: number;
  at: string;
  tz: string;
  wait_min: number;
  busy: boolean;
  usual_min: number;
  note: string;
}

export interface RouteTimeWindow {
  id: string;
  name: string;
  km: number;
  at: string;
  tz: string;
  hours: string;
  every_day: boolean;
  min_weight_t: number;
  note: string;
}

export interface MapPin {
  id: string;
  reference: string;
  status: TripStatus;
  level: number | null;
  origin: [number, number];
  destination: [number, number];
  origin_label: string;
  destination_label: string;
  watch: [number, number] | null;
  departure: string;
}

export type ApiKeyAccess = "read" | "write";

export interface ApiKey {
  id: string;
  name: string;
  access: ApiKeyAccess;
  prefix: string;
  created_at: string;
  created_by_name: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export type WebhookEvent = "trip.risk_changed" | "trip.started" | "trip.completed" | "road_report.created";
export const WEBHOOK_EVENTS: WebhookEvent[] = [
  "trip.risk_changed",
  "trip.started",
  "trip.completed",
  "road_report.created",
];

export interface Webhook {
  id: string;
  url: string;
  events: WebhookEvent[];
  is_active: boolean;
  created_at: string;
  last_delivery_at: string | null;
  last_status: string;
  failures: number;
}

export type RoadReportKind = "closed" | "accident" | "flooding" | "weather" | "other";
export const ROAD_REPORT_KINDS: RoadReportKind[] = ["closed", "accident", "flooding", "weather", "other"];

export interface RoadReportInput {
  kind: RoadReportKind;
  note: string;
  lat?: number;
  lon?: number;
}

export interface RoadReport {
  id: string;
  kind: RoadReportKind;
  note: string;
  lat: number | null;
  lon: number | null;
  created_at: string;
  resolved_at: string | null;
  trip: { id: string; reference: string; origin: string; destination: string } | null;
  reported_by: string;
}

export type SetupStep = "vehicle" | "driver" | "trip" | "team";
export const SETUP_STEPS: SetupStep[] = ["vehicle", "driver", "trip", "team"];

export interface Overview {
  now: string;
  today: string;
  counts: {
    on_road: number;
    leaving_today: number;
    attention: number;
    awaiting_approval: number;
    finished_today: number;
  };
  risk_ahead: Record<"low" | "moderate" | "high" | "severe" | "no_travel" | "unchecked", number>;
  attention: Trip[];
  next_departures: Trip[];
  approvals: Trip[];
  map: MapPin[];
  /** What drivers reported in the last 12 hours that nobody has closed yet. */
  road_reports: RoadReport[];
  truncated: boolean;
  /** First steps of a new company, for the getting-started checklist. */
  setup: Record<SetupStep, boolean>;
}

export type AuditType = "company" | "member" | "invitation" | "vehicle" | "driver" | "route" | "trip" | "billing";
export const AUDIT_TYPES: AuditType[] = [
  "trip",
  "vehicle",
  "driver",
  "route",
  "member",
  "invitation",
  "company",
  "billing",
];

export interface AuditEvent {
  id: number;
  created_at: string;
  actor: { name: string; email: string } | null;
  action: string;
  target_type: AuditType;
  target_id: string;
  target_label: string;
  changes: Record<string, [unknown, unknown]>;
  ip: string | null;
}

export interface ReportSummary {
  from: string;
  to: string;
  trips: number;
  by_status: Record<TripStatus, number>;
  by_max_level: Record<"low" | "moderate" | "high" | "severe" | "no_travel" | "unchecked", number>;
  distance_km: number;
  risky_km: number;
  approvals: { approved: number; rejected: number; pending: number };
}
