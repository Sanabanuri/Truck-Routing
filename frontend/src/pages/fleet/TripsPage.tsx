import { type FormEvent, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Badge,
  Button,
  EmptyState,
  Modal,
  Notice,
  PageHeader,
  SelectField,
  SkeletonRows,
  TextField,
} from "../../components/kit";
import { Lane, Swatch } from "../../components/ui";
import { ApiError } from "../../lib/api";
import {
  type Driver,
  type FleetVehicle,
  NEXT_STATUS,
  TRIP_STATUSES,
  type Trip,
  type TripStatus,
  fleetApi,
} from "../../lib/fleet";
import { levelKey, watchText } from "../../lib/alerts";
import { ago, dateTime, duration, km, nextHour, RISK, shortPlace, toLocalInput } from "../../lib/format";
import { Link } from "../../lib/Link";
import { navigate, useSearch } from "../../lib/router";
import { useSession } from "../../lib/useSession";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";
import { RouteFields } from "./routeFields";
import { type RouteState, plannerLink, toPlace, toPoint } from "./route";

const STATUS_TONE: Record<TripStatus, "neutral" | "green" | "amber" | "ink"> = {
  planned: "neutral",
  in_progress: "amber",
  completed: "green",
  cancelled: "neutral",
};

export interface TripDraft {
  route: RouteState;
  vehicle?: string | null;
  departure?: string;
}

export function TripEditor({
  trip,
  draft,
  vehicles,
  drivers,
  onClose,
  onSaved,
}: {
  trip: Trip | null;
  draft?: TripDraft;
  vehicles: FleetVehicle[];
  drivers: Driver[];
  onClose: () => void;
  onSaved: (planned: boolean) => void;
}) {
  const { t } = useTranslation();
  const { active } = useSession();
  const orgId = active?.organization.id ?? "";
  const [route, setRoute] = useState<RouteState>(
    () =>
      draft?.route ?? {
        origin: toPlace(trip?.origin),
        destination: toPlace(trip?.destination),
        region: trip?.region ?? active?.organization.region ?? "",
        interval_km: trip?.interval_km ?? 25,
        rest_stops: trip?.rest_stops ?? true,
      },
  );
  const [departure, setDeparture] = useState(() =>
    toLocalInput(trip ? new Date(trip.departure) : draft?.departure ? new Date(draft.departure) : nextHour()),
  );
  const usable = vehicles.filter((v) => v.is_active || v.id === trip?.vehicle);
  const [vehicle, setVehicle] = useState(trip?.vehicle ?? draft?.vehicle ?? usable[0]?.id ?? "");
  const [driver, setDriver] = useState(trip?.driver ?? "");
  const [reference, setReference] = useState(trip?.reference ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!route.origin || !route.destination) {
      setError(new ApiError(t("form.pickBoth")));
      return;
    }
    setBusy(true);
    setError(null);
    const body = {
      origin: toPoint(route.origin),
      destination: toPoint(route.destination),
      region: route.region,
      interval_km: route.interval_km,
      rest_stops: route.rest_stops,
      departure: new Date(departure).toISOString(),
      vehicle,
      driver: driver || null,
      reference: reference.trim(),
    };
    try {
      const saved = trip ? await fleetApi.trips.update(orgId, trip.id, body) : await fleetApi.trips.create(orgId, body);
      // Plan straight away when the departure is within the forecast; a failure leaves it unplanned.
      let planned = false;
      if (!saved.summary) {
        planned = await fleetApi.trips.plan(orgId, saved.id).then(
          () => true,
          () => false,
        );
      }
      onSaved(planned);
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };

  const locked = trip !== null && trip.status !== "planned";
  return (
    <Modal
      open
      wide
      onClose={onClose}
      title={trip ? t("trips.edit") : t("trips.add")}
      footer={
        <>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="submit" form="trip-form" variant="primary" busy={busy} disabled={!vehicle}>
            {t("trips.saveAndPlan")}
          </Button>
        </>
      }
    >
      <form id="trip-form" onSubmit={submit} className="grid gap-3.5 sm:grid-cols-2" noValidate>
        {error && (Object.keys(error.fields).length === 0 || error.fields.detail) && (
          <div className="sm:col-span-2">
            <Notice tone="error">{error.message}</Notice>
          </div>
        )}
        {usable.length === 0 && (
          <div className="sm:col-span-2">
            <Notice>
              {t("trips.needVehicle")}{" "}
              <Link to="/fleet/vehicles" className="font-semibold underline">
                {t("vehicles.add")}
              </Link>
            </Notice>
          </div>
        )}
        {locked && (
          <div className="sm:col-span-2">
            <Notice>{t("trips.locked")}</Notice>
          </div>
        )}
        <fieldset disabled={locked} className="contents">
          <RouteFields value={route} onChange={setRoute} errors={error?.fields} />
          <TextField
            label={t("form.departure")}
            type="datetime-local"
            value={departure}
            onChange={(e) => setDeparture(e.target.value)}
            error={error?.fields.departure}
            hint={t("trips.departureHint")}
          />
          <SelectField
            label={t("trips.vehicle")}
            value={vehicle}
            onChange={(e) => setVehicle(e.target.value)}
            error={error?.fields.vehicle}
          >
            {usable.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} · {v.registration}
              </option>
            ))}
          </SelectField>
        </fieldset>
        <SelectField
          label={t("trips.driver")}
          value={driver}
          onChange={(e) => setDriver(e.target.value)}
          error={error?.fields.driver}
        >
          <option value="">{t("trips.noDriver")}</option>
          {drivers
            .filter((d) => d.is_active || d.id === trip?.driver)
            .map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
        </SelectField>
        <TextField
          label={t("trips.reference")}
          value={reference}
          onChange={(e) => setReference(e.target.value)}
          maxLength={60}
          placeholder={t("trips.referencePlaceholder")}
          error={error?.fields.reference}
        />
      </form>
    </Modal>
  );
}

function RiskCell({ trip }: { trip: Trip }) {
  const { t } = useTranslation();
  const s = trip.summary;
  if (!s) return <span className="text-[13px] text-muted">{t("trips.notPlanned")}</span>;
  if (s.status !== "ok" || !s.route) {
    return <Badge tone="red">{s.status === "no_routes" ? t("trips.noRoute") : t("trips.noSafeRoute")}</Badge>;
  }
  const live = trip.status === "planned" || trip.status === "in_progress";
  // While the trip is live, what matters is the worst still ahead; afterwards, the whole route.
  const ahead = live && s.watch != null;
  const level = ahead ? s.watch!.level : s.route.max_level;
  const key = levelKey(level);
  const detail = ahead && level > 0 ? watchText(s.watch, t) : "";
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="inline-flex items-center gap-1.5 font-medium">
        <Swatch color={RISK[key].color} />
        {t(`risk.${key}`)}
        {ahead && <span className="font-normal text-muted">{t("trips.ahead")}</span>}
      </span>
      {detail && <span className="text-pretty text-[12px] text-ink-2">{detail}</span>}
      <span className="text-[12px] tabular-nums text-muted">
        <bdi>
          {km(s.route.distance_km)} · {duration(s.route.duration_hours)}
        </bdi>
        {!s.route.truck_aware && ` · ${t("trips.carRouting")}`}
      </span>
      {live && trip.planned_at && (
        <span className="text-[12px] text-muted">{t("trips.checked", { when: ago(trip.planned_at) })}</span>
      )}
    </div>
  );
}

/** With approvals on, a trip starts only once planned, and approved if its risk called for it. */
function canStart(trip: Trip, approvalsOn: boolean): boolean {
  if (!approvalsOn) return true;
  return trip.summary !== null && (trip.approval === "" || trip.approval === "approved");
}

/** Where the trip stands with the safety sign-off, when it needs one. */
function ApprovalLine({ trip }: { trip: Trip }) {
  const { t } = useTranslation();
  if (!trip.approval || trip.status !== "planned") return null;
  const level = t(`risk.${levelKey(trip.approval_level ?? 2)}`);
  const by = trip.approval_by_name ?? t("approval.someone");
  const text =
    trip.approval === "pending"
      ? t("approval.pending", { level })
      : trip.approval === "approved"
        ? t("approval.approvedBy", { name: by, when: ago(trip.approval_at ?? trip.created_at) })
        : t("approval.rejectedBy", { name: by, when: ago(trip.approval_at ?? trip.created_at) });
  const tone =
    trip.approval === "pending"
      ? "bg-amber-soft text-ink"
      : trip.approval === "approved"
        ? "bg-sign-soft text-sign"
        : "bg-alert text-alert-ink";
  return (
    <div className={`mx-3 mb-3 rounded-xl px-3 py-2 text-[13px] leading-snug ${tone}`}>
      <span className="font-medium">{text}</span>
      {trip.approval_note && <span className="mt-0.5 block text-[12.5px] opacity-90">“{trip.approval_note}”</span>}
    </div>
  );
}

function ApprovalDialog({
  trip,
  onClose,
  onDone,
}: {
  trip: Trip;
  onClose: () => void;
  onDone: (approved: boolean) => void;
}) {
  const { t } = useTranslation();
  const { active } = useSession();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const watch = trip.summary?.watch;

  const decide = async (decision: "approve" | "reject") => {
    if (decision === "reject" && !note.trim()) {
      setError(t("approval.reasonNeeded"));
      return;
    }
    setBusy(decision);
    setError(null);
    try {
      await fleetApi.trips.decide(active?.organization.id ?? "", trip.id, decision, note);
      onDone(decision === "approve");
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  };

  return (
    <Modal
      open
      title={t("approval.title")}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy !== null}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" busy={busy === "reject"} disabled={busy !== null} onClick={() => decide("reject")}>
            {t("approval.reject")}
          </Button>
          <Button
            variant="primary"
            busy={busy === "approve"}
            disabled={busy !== null}
            onClick={() => decide("approve")}
          >
            {t("approval.approve")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="rounded-xl bg-sand px-3.5 py-3 text-[13.5px]">
          <p className="font-semibold">
            <Lane from={shortPlace(trip.origin.label)} to={shortPlace(trip.destination.label)} />
          </p>
          <p className="mt-0.5 text-ink-2">
            {dateTime(trip.departure)} · {trip.vehicle_name}
            {trip.driver_name && <> · {trip.driver_name}</>}
          </p>
          {watch && (
            <p className="mt-2 inline-flex flex-wrap items-center gap-1.5 font-medium">
              <Swatch color={RISK[levelKey(watch.level)].color} />
              {t(`risk.${levelKey(watch.level)}`)}
              {watch.level > 0 && <span className="font-normal text-ink-2">· {watchText(watch, t)}</span>}
            </p>
          )}
        </div>
        <TextField
          label={t("approval.note")}
          hint={t("approval.noteHint")}
          value={note}
          maxLength={300}
          onChange={(e) => setNote(e.target.value)}
        />
        {error && <Notice tone="error">{error}</Notice>}
      </div>
    </Modal>
  );
}

const PAGE_SIZE = 25;

export function TripsPage() {
  const { t } = useTranslation();
  const { can, active } = useSession();
  const orgId = active?.organization.id ?? "";
  const urlSearch = useSearch();
  const [status, setStatus] = useState<TripStatus | "">(() => {
    const s = new URLSearchParams(urlSearch).get("status");
    return TRIP_STATUSES.includes(s as TripStatus) ? (s as TripStatus) : "";
  });
  const [pendingOnly, setPendingOnly] = useState(() => new URLSearchParams(urlSearch).get("approval") === "pending");
  const [deciding, setDeciding] = useState<Trip | null>(null);
  const [q, setQ] = useState(() => new URLSearchParams(urlSearch).get("q") ?? "");
  const [query, setQuery] = useState(q.trim());
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Trip | "new" | null>(null);
  const [notice, setNotice] = useState<{
    tone: "success" | "error";
    text: string;
  } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const manage = can("trips.manage");
  const drive = !manage && can("trips.drive");
  const approve = can("trips.approve");
  const approvalsOn = (active?.organization.approval_from ?? 0) > 0;

  // Opening an alert or the overview lands here with ?q= / ?status= / ?approval=, also when this page is open.
  useEffect(() => {
    const params = new URLSearchParams(urlSearch);
    const fromUrl = params.get("q");
    if (fromUrl !== null) setQ(fromUrl);
    const s = params.get("status");
    if (s !== null) setStatus(TRIP_STATUSES.includes(s as TripStatus) ? (s as TripStatus) : "");
    if (params.has("approval")) setPendingOnly(params.get("approval") === "pending");
  }, [urlSearch]);

  useEffect(() => {
    const id = setTimeout(() => {
      setQuery(q.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(id);
  }, [q]);

  const search = useMemo(() => {
    const p = new URLSearchParams({
      page: String(page),
      page_size: String(PAGE_SIZE),
    });
    if (status) p.set("status", status);
    if (query) p.set("q", query);
    if (pendingOnly) p.set("approval", "pending");
    return `?${p}`;
  }, [page, status, query, pendingOnly]);

  const trips = useOrgData((org, signal) => fleetApi.trips.page(org, search, signal), search);
  const vehicles = useOrgData((org, signal) => fleetApi.vehicles.list(org, "", signal));
  const drivers = useOrgData((org, signal) =>
    can("drivers.view") ? fleetApi.drivers.list(org, "", signal) : Promise.resolve([] as Driver[]),
  );
  const { reload } = trips;

  const vehicleById = useMemo(() => new Map((vehicles.data ?? []).map((v) => [v.id, v])), [vehicles.data]);

  const act = async (trip: Trip, fn: () => Promise<unknown>, success?: string) => {
    setBusyId(trip.id);
    setNotice(null);
    try {
      await fn();
      if (success) setNotice({ tone: "success", text: success });
      reload();
    } catch (e) {
      setNotice({ tone: "error", text: (e as Error).message });
    } finally {
      setBusyId(null);
    }
  };

  const data = trips.data;
  const pages = data ? Math.max(1, Math.ceil(data.count / PAGE_SIZE)) : 1;

  return (
    <FleetLayout>
      <PageHeader
        title={t("fleet.nav.trips")}
        subtitle={manage ? t("trips.subtitle") : t("trips.subtitleOwn")}
        actions={
          manage && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              {t("trips.add")}
            </Button>
          )
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div
          className="inline-flex flex-wrap gap-0.5 rounded-full bg-sand p-[3px]"
          role="radiogroup"
          aria-label={t("common.status")}
        >
          {(["", ...TRIP_STATUSES] as const).map((s) => (
            <button
              key={s || "all"}
              type="button"
              role="radio"
              aria-checked={status === s}
              onClick={() => {
                setStatus(s);
                setPage(1);
              }}
              className={`rounded-full px-3.5 py-1.5 text-[13px] font-medium transition ${status === s ? "bg-card text-ink shadow-sm" : "text-ink-2 hover:text-ink"}`}
            >
              {s ? t(`trips.status.${s}`) : t("common.all")}
            </button>
          ))}
        </div>
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("trips.search")}
          aria-label={t("trips.search")}
          maxLength={100}
          className="h-9 min-w-[200px] flex-1 rounded-full border border-line-2 bg-card px-4 text-[13.5px] transition placeholder:text-muted focus:border-accent focus:outline-none focus:ring-4 focus:ring-accent/15 sm:max-w-xs"
        />
        {(approvalsOn || pendingOnly) && (
          <button
            type="button"
            aria-pressed={pendingOnly}
            onClick={() => {
              setPendingOnly((v) => !v);
              setPage(1);
              // Drop the ?approval= the overview linked here with, so a reload shows what's on screen.
              if (new URLSearchParams(urlSearch).has("approval")) navigate("/fleet/trips", { replace: true });
            }}
            className={`h-9 rounded-full border px-3.5 text-[13px] font-medium transition ${
              pendingOnly ? "border-ink bg-ink text-on-ink" : "border-line-2 bg-card text-ink-2 hover:text-ink"
            }`}
          >
            {t("approval.filter")}
          </button>
        )}
      </div>

      {(trips.error || notice) && (
        <div className="mb-4">
          <Notice tone={notice?.tone ?? "error"}>{trips.error ?? notice?.text}</Notice>
        </div>
      )}
      {!data && !trips.error && <SkeletonRows rows={5} />}
      {data && data.count === 0 && (
        <EmptyState
          title={query || status || pendingOnly ? t("trips.noMatch") : t("trips.emptyTitle")}
          body={query || status || pendingOnly ? undefined : manage ? t("trips.emptyBody") : t("trips.emptyBodyOwn")}
          action={
            manage &&
            !query &&
            !status &&
            !pendingOnly && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t("trips.add")}
              </Button>
            )
          }
        />
      )}
      {data && data.count > 0 && (
        <ul className="flex flex-col gap-2.5">
          {data.results.map((trip) => (
            <li key={trip.id} className="rounded-2xl border border-line bg-card shadow-card">
              <div className="grid gap-3 p-4 sm:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_minmax(0,1fr)] sm:items-start">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="font-display text-[16px] font-semibold">
                      <Lane from={shortPlace(trip.origin.label)} to={shortPlace(trip.destination.label)} />
                    </strong>
                    <Badge tone={STATUS_TONE[trip.status]}>{t(`trips.status.${trip.status}`)}</Badge>
                  </div>
                  <p className="mt-0.5 text-[12.5px] text-muted">
                    {dateTime(trip.departure)}
                    {trip.reference && (
                      <>
                        {" · "}
                        <bdi>{trip.reference}</bdi>
                      </>
                    )}
                  </p>
                </div>
                <div className="text-[13px]">
                  <p className="font-medium">{trip.vehicle_name}</p>
                  <p className="text-muted">
                    <bdi dir="ltr">{trip.vehicle_registration}</bdi>
                    {trip.driver_name && <> · {trip.driver_name}</>}
                  </p>
                </div>
                <RiskCell trip={trip} />
              </div>
              <ApprovalLine trip={trip} />
              <div className="flex flex-wrap items-center justify-end gap-1 border-t border-line px-3 py-2">
                <Link
                  to={plannerLink(trip, vehicleById.get(trip.vehicle), trip.departure)}
                  className="inline-flex h-8 items-center rounded-full border border-line-2 bg-card px-3.5 text-[13px] font-medium transition hover:bg-hover"
                >
                  {t("trips.openMap")}
                </Link>
                {manage && (trip.status === "planned" || trip.status === "in_progress") && (
                  <Button
                    size="sm"
                    busy={busyId === trip.id}
                    onClick={() => act(trip, () => fleetApi.trips.plan(orgId, trip.id), t("trips.replanned"))}
                  >
                    {t("trips.replan")}
                  </Button>
                )}
                {manage &&
                  NEXT_STATUS[trip.status]
                    // A trip waiting for (or refused) its safety sign-off can't start yet.
                    .filter((next) => next !== "in_progress" || canStart(trip, approvalsOn))
                    .map((next) => (
                      <Button
                        key={next}
                        size="sm"
                        variant={next === "cancelled" ? "ghost" : "secondary"}
                        disabled={busyId === trip.id}
                        onClick={() =>
                          act(trip, () =>
                            fleetApi.trips.update(orgId, trip.id, {
                              status: next,
                            }),
                          )
                        }
                      >
                        {t(`trips.to.${next}`)}
                      </Button>
                    ))}
                {drive &&
                  (trip.status === "in_progress" || (trip.status === "planned" && canStart(trip, approvalsOn))) && (
                  <Button
                    size="sm"
                    variant="primary"
                    busy={busyId === trip.id}
                    onClick={() =>
                      act(trip, () =>
                        fleetApi.trips.progress(
                          orgId,
                          trip.id,
                          trip.status === "planned" ? "in_progress" : "completed",
                        ),
                      )
                    }
                  >
                    {trip.status === "planned" ? t("trips.to.in_progress") : t("trips.to.completed")}
                  </Button>
                )}
                {approve && trip.status === "planned" && trip.approval === "pending" && (
                  <Button size="sm" variant="primary" onClick={() => setDeciding(trip)}>
                    {t("approval.review")}
                  </Button>
                )}
                {manage && trip.status === "planned" && (
                  <Button size="sm" variant="ghost" onClick={() => setEditing(trip)}>
                    {t("common.edit")}
                  </Button>
                )}
                {manage && (trip.status === "planned" || trip.status === "cancelled") && (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="text-danger"
                    disabled={busyId === trip.id}
                    onClick={() =>
                      window.confirm(t("trips.confirmDelete")) && act(trip, () => fleetApi.trips.remove(orgId, trip.id))
                    }
                  >
                    {t("common.delete")}
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {data && pages > 1 && (
        <nav className="mt-4 flex items-center justify-between text-[13px] text-ink-2" aria-label={t("common.pages")}>
          <span>{t("common.pageOf", { page, pages, count: data.count })}</span>
          <div className="flex gap-2">
            <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              {t("common.previous")}
            </Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
              {t("common.next")}
            </Button>
          </div>
        </nav>
      )}
      {deciding && (
        <ApprovalDialog
          trip={deciding}
          onClose={() => setDeciding(null)}
          onDone={(approved) => {
            setDeciding(null);
            setNotice({
              tone: "success",
              text: approved ? t("approval.approvedNotice") : t("approval.rejectedNotice"),
            });
            reload();
          }}
        />
      )}
      {editing && vehicles.data && (
        <TripEditor
          key={editing === "new" ? "new" : editing.id}
          trip={editing === "new" ? null : editing}
          vehicles={vehicles.data}
          drivers={drivers.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={(planned) => {
            setEditing(null);
            setNotice({
              tone: "success",
              text: planned ? t("trips.savedPlanned") : t("trips.saved"),
            });
            reload();
          }}
        />
      )}
    </FleetLayout>
  );
}
