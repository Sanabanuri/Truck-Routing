import type { IntervalKm, RegionCode } from "../types";
import { json, request } from "./api";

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
  | "trips.manage";

export interface User {
  id: number;
  email: string;
  full_name: string;
}

export interface Organization {
  id: string;
  name: string;
  region: RegionCode;
  created_at: string;
}

export interface MembershipSummary {
  id: number;
  organization: Organization;
  role: Role;
  permissions: Perm[];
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

export interface Driver {
  id: string;
  name: string;
  phone: string;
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
  } | null;
  best_departure: { departure: string; improves_on_now: boolean } | null;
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
  created_by_name: string | null;
  created_at: string;
}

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
export type DriverInput = Omit<Driver, "id" | "member_email">;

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
  updateOrg: (id: string, body: Partial<{ name: string; region: RegionCode }>) =>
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
  },
};
