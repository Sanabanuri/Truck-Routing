import { lazy, memo, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { CheckpointList } from "./components/CheckpointList";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { DepartureOptions } from "./components/DepartureOptions";
import { PlanningLoader } from "./components/PlanningLoader";
import { tripFromQuery, tripToQuery } from "./lib/share";
import { type Theme, useTheme } from "./lib/theme";
import { ForecastDock } from "./components/ForecastDock";
import { AlertsBell } from "./components/Alerts";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { AccountMenu, Brand, ThemeButton } from "./components/Chrome";
import { MapView } from "./components/MapView";
import { RiskRules } from "./components/RiskRules";
import { StopsSummary } from "./components/RouteStops";
import { type RouteStopsState, useRouteStops } from "./lib/stops";
import { RouteCard } from "./components/RouteCard";
import { TripForm } from "./components/TripForm";
import { api } from "./lib/api";
import { type FleetVehicle, fleetApi } from "./lib/fleet";
import { Link } from "./lib/Link";
import { useSession } from "./lib/useSession";
import { RISK, RISK_KEYS, km, routeName, shortPlace, tonnes, when } from "./lib/format";
import { headlineText } from "./lib/risk";
import { Lane, Swatch } from "./components/ui";
import type { Checkpoint, Heatmap, Plan, PlanRequest } from "./types";

const SaveTripDialog = lazy(() => import("./pages/fleet/SaveTripDialog"));

/** The fleet vehicle a shared or fleet link names (`&vehicle=<uuid>`). */
function vehicleFromQuery(search: string): string | null {
  const v = new URLSearchParams(search).get("vehicle");
  return v && /^[0-9a-f-]{36}$/i.test(v) ? v : null;
}

const queryFor = (req: PlanRequest, vehicleId: string | null) =>
  `${tripToQuery(req)}${vehicleId ? `&vehicle=${vehicleId}` : ""}`;

function useIsNarrow() {
  const q = "(max-width: 767px)"; // Tailwind md breakpoint
  const [narrow, setNarrow] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const m = window.matchMedia(q);
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return narrow;
}

interface PanelProps {
  plan: Plan | null;
  lastRequest: PlanRequest | null;
  /** The trip being planned right now (e.g. opened from a shared link). */
  pending: PlanRequest | null;
  busy: boolean;
  error: string | null;
  editing: boolean;
  selectedId: string | null;
  routeStops: RouteStopsState;
  activeCheckpoint: number | null;
  onSubmit: (r: PlanRequest, vehicleId: string | null) => void;
  /** The signed-in organization's active vehicles (null when signed out or none visible). */
  fleet: FleetVehicle[] | null;
  vehicleId: string | null;
  onPickDeparture: (iso: string) => void;
  onEdit: () => void;
  theme: Theme;
  onToggleTheme: () => void;
  onSelect: (id: string) => void;
  onHoverRoute: (id: string | null) => void;
  onHoverCheckpoint: (i: number | null) => void;
  onFocusCheckpoint: (cp: Checkpoint) => void;
}

function CopyLink() {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      title={t("share.title")}
      onClick={() => {
        navigator.clipboard?.writeText(window.location.href).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1600);
        });
      }}
      className="whitespace-nowrap rounded-[7px] border border-line-2 bg-card px-3 py-1.5 font-medium hover:border-ink-2"
    >
      {copied ? t("share.copied") : t("share.button")}
    </button>
  );
}

/** Save the planned trip to the fleet: shown to people who can schedule trips. */
function SaveToFleet({ request, vehicleId }: { request: PlanRequest; vehicleId: string | null }) {
  const { t } = useTranslation();
  const { user, active, can } = useSession();
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(false);
  if (!user || !active || !can("trips.manage")) return null;
  if (saved) {
    return (
      <Link
        to="/fleet/trips"
        className="whitespace-nowrap rounded-[7px] bg-sign px-3 py-1.5 font-semibold text-white hover:opacity-90"
      >
        {t("trip.savedOpen")}
      </Link>
    );
  }
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="whitespace-nowrap rounded-full bg-accent px-3.5 py-1.5 font-medium text-white transition hover:bg-accent-hover"
      >
        {t("trip.save")}
      </button>
      {open && (
        <Suspense fallback={null}>
          <SaveTripDialog
            request={request}
            vehicleId={vehicleId}
            onClose={() => setOpen(false)}
            onSaved={() => {
              setOpen(false);
              setSaved(true);
            }}
          />
        </Suspense>
      )}
    </>
  );
}

const Panel = memo(function Panel(p: PanelProps) {
  const { t } = useTranslation();
  const { plan, lastRequest, busy, error, editing, selectedId } = p;
  // While a trip is being planned the form shows it, so a shared link (or a
  // failed attempt) never leaves the user looking at an empty form.
  const formTrip = (busy || error ? p.pending : null) ?? lastRequest;
  const rec = plan?.recommendation;
  const ranked = plan && rec ? rec.ranking.map((id) => plan.routes.find((r) => r.id === id)!) : [];
  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;
  const showForm = editing || !plan;

  return (
    <aside className="z-[2] flex min-h-0 flex-col border-line bg-panel max-md:row-start-2 max-md:border-t md:border-e">
      <header className="flex items-center gap-3 border-b border-line px-4 py-2.5 md:px-5 md:pb-3.5 md:pt-4">
        <Brand tagline={t("brand.tagline")} />
        <div className="ms-auto flex items-center gap-2">
          <LanguageSwitcher />
          <ThemeButton theme={p.theme} onToggle={p.onToggleTheme} />
          <AlertsBell />
          <AccountMenu />
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 pb-6 pt-4 [scrollbar-color:var(--color-line-2)_transparent] [scrollbar-width:thin] md:px-5">
        <div hidden={!showForm}>
          {/* Remount when a trip arrives from a link or a departure option, so the form shows it. */}
          <TripForm
            key={`${formTrip ? tripToQuery(formTrip) : "new"}|${p.fleet ? "fleet" : ""}`}
            initial={formTrip}
            busy={busy}
            fleet={p.fleet}
            initialVehicleId={p.vehicleId}
            onSubmit={p.onSubmit}
          />
        </div>

        {!showForm && lastRequest && (
          <div className="flex flex-col gap-2.5 rounded-[10px] bg-sand px-3.5 py-3">
            <div>
              <strong className="block font-display text-lg font-semibold">
                <Lane from={shortPlace(lastRequest.origin.label)} to={shortPlace(lastRequest.destination.label)} />
              </strong>
              <span className="text-[12.5px] text-ink-2">
                {t("trip.summary", {
                  when: when(lastRequest.departure),
                  weight: tonnes(lastRequest.vehicle.gross_weight_t),
                  interval: km(lastRequest.interval_km),
                })}
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <SaveToFleet request={lastRequest} vehicleId={p.vehicleId} />
              <CopyLink />
              <button
                type="button"
                onClick={p.onEdit}
                className="whitespace-nowrap rounded-[7px] border border-line-2 bg-card px-3 py-1.5 font-medium hover:border-ink-2"
              >
                {t("trip.edit")}
              </button>
            </div>
          </div>
        )}

        {error && (
          <div role="alert" className="mt-3.5 rounded-lg border border-alert-line bg-alert px-3 py-2.5 text-alert-ink">
            {error}
          </div>
        )}

        {busy && !plan && (
          <div className="mt-4 flex flex-col gap-2.5" aria-hidden>
            {[0, 1, 2].map((i) => (
              <div
                key={i}
                className="h-[132px] animate-shimmer rounded-[10px] bg-[linear-gradient(90deg,var(--color-sand)_0%,var(--color-panel)_40%,var(--color-sand)_80%)] bg-size-[200%_100%]"
              />
            ))}
          </div>
        )}

        {plan && rec && (
          <section
            aria-live="polite"
            className={`mt-3.5 animate-rise transition-opacity ${busy ? "pointer-events-none opacity-50" : ""}`}
          >
            <div className={`rounded-[10px] px-3.5 py-3 text-white ${rec.status === "ok" ? "bg-sign" : "bg-plum"}`}>
              <span className="font-display text-xl font-bold tracking-[0.01em]">
                {rec.status === "ok"
                  ? t("recommendation.take", {
                      name: routeName(plan.routes.find((r) => r.id === rec.route_id)?.name ?? ""),
                    })
                  : t("recommendation.hold")}
              </span>
              {rec.headline && <p className="mt-0.5 text-white/85">{headlineText(rec.headline)}</p>}
            </div>

            <DepartureOptions
              options={plan.departure_options}
              best={plan.best_departure}
              tz={plan.routes[0]?.origin_tz}
              onPick={p.onPickDeparture}
              disabled={busy}
            />

            <div className="mt-3 flex flex-col gap-2.5">
              {ranked.map((r, i) => (
                <RouteCard
                  key={r.id}
                  route={r}
                  rank={i + 1}
                  recommended={r.id === rec.route_id}
                  whyNot={rec.why_not[r.id]}
                  selected={r.id === selectedId}
                  onSelect={() => p.onSelect(r.id)}
                  onHover={(h) => p.onHoverRoute(h ? r.id : null)}
                />
              ))}
            </div>

            {selected && <StopsSummary stops={p.routeStops} />}
            {selected && (
              <div className="mt-5">
                <div className="flex items-baseline justify-between gap-2 border-b border-line pb-2">
                  <h2 className="font-display text-lg font-semibold">
                    {t("checkpoints.heading", {
                      name: routeName(selected.name),
                    })}
                  </h2>
                  <span className="text-xs text-muted">
                    {t("checkpoints.count", {
                      n: selected.checkpoints.length,
                      interval: km(plan.request.interval_km),
                    })}
                  </span>
                </div>
                <CheckpointList
                  route={selected}
                  activeIndex={p.activeCheckpoint}
                  onHover={p.onHoverCheckpoint}
                  onFocus={p.onFocusCheckpoint}
                />
              </div>
            )}
          </section>
        )}

        <RiskRules profile={plan?.region} fallback={lastRequest?.region} />
        <p className="mt-4 text-[11.5px] leading-relaxed text-ink-2">{t("advisory.planner")}</p>
        <footer className="mt-2 text-[11px] text-muted">{t("footer.credits")}</footer>
      </div>
    </aside>
  );
});

/** Active vehicles of the signed-in organization, for the planner's vehicle picker. */
function useFleetVehicles(): FleetVehicle[] | null {
  const { active, can } = useSession();
  const orgId = active?.organization.id;
  const allowed = can("vehicles.view");
  const [state, setState] = useState<{ org: string; vehicles: FleetVehicle[] } | null>(null);
  useEffect(() => {
    if (!orgId || !allowed) return;
    const ctrl = new AbortController();
    fleetApi.vehicles.list(orgId, "?active=true", ctrl.signal).then(
      (vehicles) => setState({ org: orgId, vehicles }),
      () => undefined, // the planner works without the picker
    );
    return () => ctrl.abort();
  }, [orgId, allowed]);
  // Never offer another organization's vehicles after a switch or sign-out.
  return allowed && state && state.org === orgId ? state.vehicles : null;
}

export default function App() {
  const { t } = useTranslation();
  const [theme, toggleTheme] = useTheme();
  const narrow = useIsNarrow();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [lastRequest, setLastRequest] = useState<PlanRequest | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoveredRouteId, setHoveredRouteId] = useState<string | null>(null);
  const [activeCheckpoint, setActiveCheckpoint] = useState<number | null>(null);
  const [focus, setFocus] = useState<Checkpoint | null>(null);
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null);
  const [heatState, setHeatState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [heatError, setHeatError] = useState<string | null>(null);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const inflight = useRef<AbortController | null>(null);
  const [pending, setPending] = useState<PlanRequest | null>(null);
  const [vehicleId, setVehicleId] = useState<string | null>(() => vehicleFromQuery(window.location.search));
  const fleet = useFleetVehicles();

  const submit = useCallback(async (req: PlanRequest, vehicle: string | null = null) => {
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setBusy(true);
    setPending(req);
    setError(null);
    setPlaying(false);
    try {
      const result = await api.plan(req, ctrl.signal);
      setPlan(result);
      setLastRequest(req);
      setVehicleId(vehicle);
      window.history.replaceState(null, "", queryFor(req, vehicle));
      setSelectedId(result.recommendation.route_id ?? result.recommendation.ranking[0] ?? null);
      setEditing(false);
      setHour(0);
      setActiveCheckpoint(null);

      // The heatmap is a second request so routes appear as soon as they're ready.
      setHeatmap(null);
      setHeatState("loading");
      api
        .heatmap(
          result.routes.map((r) => r.corridor),
          result.request.departure,
          result.request.vehicle.gross_weight_t,
          result.request.region,
          ctrl.signal,
        )
        .then((h) => {
          setHeatmap(h);
          setHeatState("ready");
        })
        .catch((e: Error) => {
          if (e.name === "AbortError") return;
          setHeatState("error");
          setHeatError(e.message);
        });
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally {
      if (inflight.current === ctrl) setBusy(false);
    }
  }, []);

  // Open straight into a trip when the URL carries one (shared link).
  useEffect(() => {
    const trip = tripFromQuery(window.location.search);
    if (trip) submit(trip, vehicleFromQuery(window.location.search));
  }, [submit]);

  const lastRequestRef = useRef(lastRequest);
  lastRequestRef.current = lastRequest;
  const vehicleIdRef = useRef(vehicleId);
  vehicleIdRef.current = vehicleId;
  const onPickDeparture = useCallback(
    (iso: string) => {
      const last = lastRequestRef.current;
      if (last) submit({ ...last, departure: iso }, vehicleIdRef.current);
    },
    [submit],
  );

  const onEdit = useCallback(() => setEditing(true), []);
  const onSelect = useCallback((id: string) => {
    setSelectedId(id);
    setActiveCheckpoint(null);
  }, []);
  const selectedRoute = useMemo(() => plan?.routes.find((r) => r.id === selectedId) ?? null, [plan, selectedId]);
  const routeStops = useRouteStops(selectedRoute);
  const bottomInset = narrow ? 90 : 110;

  return (
    <div className="grid h-dvh overflow-hidden bg-paper font-sans text-sm leading-snug text-ink antialiased max-md:grid-rows-[55%_45%] md:grid-cols-[408px_1fr]">
      <Panel
        plan={plan}
        lastRequest={lastRequest}
        pending={pending}
        busy={busy}
        error={error}
        editing={editing}
        selectedId={selectedId}
        routeStops={routeStops}
        activeCheckpoint={activeCheckpoint}
        onSubmit={submit}
        fleet={fleet}
        vehicleId={vehicleId}
        onPickDeparture={onPickDeparture}
        onEdit={onEdit}
        theme={theme}
        onToggleTheme={toggleTheme}
        onSelect={onSelect}
        onHoverRoute={setHoveredRouteId}
        onHoverCheckpoint={setActiveCheckpoint}
        onFocusCheckpoint={setFocus}
      />
      {/* The map keeps left-to-right placement in every language: its controls never flip. */}
      <main className="relative min-h-0 min-w-0 max-md:row-start-1">
        <ErrorBoundary
          fallback={
            <div role="alert" className="grid h-full place-items-center bg-sand/40 p-6 text-center text-sm text-ink-2">
              {t("map.failed")}
            </div>
          }
        >
          <MapView
            plan={plan}
            selectedId={selectedId}
            pois={routeStops.data?.stops ?? null}
            hoveredRouteId={hoveredRouteId}
            heatmap={heatmap}
            showHeatmap={showHeatmap}
            hour={hour}
            activeCheckpoint={activeCheckpoint}
            focus={focus}
            bottomInset={bottomInset}
            theme={theme}
            onSelectRoute={onSelect}
            onHoverCheckpoint={setActiveCheckpoint}
          />
        </ErrorBoundary>
        {busy && (
          <PlanningLoader from={pending?.origin.label.split(",")[0]} to={pending?.destination.label.split(",")[0]} />
        )}
        <div
          aria-label={t("legend.label")}
          className="absolute left-3 top-3 flex flex-wrap gap-x-3 gap-y-1 rounded-lg bg-panel/95 px-3 py-1.5 text-xs font-medium shadow-card backdrop-blur max-md:right-14 max-md:text-[11px]"
        >
          {RISK_KEYS.map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5">
              <Swatch color={RISK[k].color} />
              {t(`risk.${k}`)}
            </span>
          ))}
        </div>
        {plan ? (
          <ForecastDock
            start={plan.request.departure}
            maxHours={48}
            hour={hour}
            onHour={setHour}
            playing={playing}
            onPlaying={setPlaying}
            route={selectedRoute}
            heatState={heatState}
            heatError={heatError}
            showHeatmap={showHeatmap}
            onShowHeatmap={setShowHeatmap}
          />
        ) : (
          <div className="absolute bottom-7 left-1/2 flex -translate-x-1/2 flex-col items-center rounded-[10px] bg-panel px-5 py-3 text-center shadow-float">
            <strong className="font-display text-lg font-semibold">{t("empty.title")}</strong>
            <span className="text-[13px] text-muted">{t("empty.body")}</span>
          </div>
        )}
      </main>
    </div>
  );
}
