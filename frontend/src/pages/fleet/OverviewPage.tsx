import { lazy, Suspense, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge, Notice, PageHeader, SkeletonRows } from "../../components/kit";
import { Lane, Swatch } from "../../components/ui";
import { api } from "../../lib/api";
import { levelKey, watchText } from "../../lib/alerts";
import { type MapPin, type Overview, type Perm, SETUP_STEPS, type SetupStep, type Trip, fleetApi } from "../../lib/fleet";
import { BROWSER_TZ, RISK, RISK_KEYS, UNKNOWN_COLOR, dayLabel, clock, shortPlace } from "../../lib/format";
import { Link } from "../../lib/Link";
import { navigate } from "../../lib/router";
import { useSession } from "../../lib/useSession";
import type { MapClosure } from "../../types";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

// MapLibre is the heaviest thing in the app: load it only on this page.
const FleetMap = lazy(() => import("../../components/FleetMap").then((m) => ({ default: m.FleetMap })));

const REFRESH_MS = 120_000;

/** The trips list, narrowed to this trip. */
function tripHref(reference: string, origin: string): string {
  return `/fleet/trips?q=${encodeURIComponent(reference || shortPlace(origin))}`;
}

function Stat({ value, label, href, tone }: { value: number; label: string; href?: string; tone?: "alert" }) {
  const body = (
    <>
      <span
        className={`block font-display text-[30px] font-semibold leading-none tabular-nums ${
          tone === "alert" && value > 0 ? "text-alert-ink" : ""
        }`}
      >
        {value}
      </span>
      <span className="mt-2 block text-[13px] text-ink-2">{label}</span>
    </>
  );
  const cls = "block rounded-2xl border border-line bg-card p-4 shadow-card";
  return href ? (
    <Link to={href} className={`${cls} transition hover:border-line-2`}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

const SETUP: Record<SetupStep, { href: string; perm: Perm }> = {
  vehicle: { href: "/fleet/vehicles", perm: "fleet.manage" },
  driver: { href: "/fleet/drivers", perm: "fleet.manage" },
  trip: { href: "/fleet/trips", perm: "trips.manage" },
  team: { href: "/fleet/members", perm: "members.manage" },
};

/** The first four things a new company does, until they're done. */
function GetStarted({ done }: { done: Overview["setup"] }) {
  const { t } = useTranslation();
  const { can } = useSession();
  const steps = SETUP_STEPS.filter((s) => can(SETUP[s].perm));
  const count = steps.filter((s) => done[s]).length;
  if (steps.length === 0 || count === steps.length) return null;
  return (
    <section className="rounded-2xl border border-line bg-card shadow-card">
      <div className="flex items-baseline justify-between gap-3 px-5 pt-4">
        <h2 className="text-[15px] font-semibold">{t("setup.title")}</h2>
        <span className="text-[12.5px] tabular-nums text-muted">
          {t("setup.progress", { done: count, total: steps.length })}
        </span>
      </div>
      <ol className="mt-2 pb-2">
        {steps.map((s) => (
          <li key={s}>
            <Link
              to={SETUP[s].href}
              className="group flex items-center gap-3 px-5 py-2.5 transition hover:bg-hover"
              aria-label={`${t(`setup.${s}.title`)}${done[s] ? ` (${t("setup.done")})` : ""}`}
            >
              <span
                aria-hidden
                className={`grid size-5 shrink-0 place-items-center rounded-full ${
                  done[s] ? "bg-sign text-white" : "border-[1.5px] border-line-2"
                }`}
              >
                {done[s] && (
                  <svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" strokeWidth="2.4">
                    <path d="M3.5 8.5l3 3 6-7" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </span>
              <span className="min-w-0 flex-1">
                <span className={`block text-[14px] font-medium ${done[s] ? "text-muted line-through" : ""}`}>
                  {t(`setup.${s}.title`)}
                </span>
                {!done[s] && <span className="block text-[12.5px] text-muted">{t(`setup.${s}.body`)}</span>}
              </span>
              {!done[s] && (
<svg
                  viewBox="0 0 16 16"
                  width="14"
                  height="14"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  aria-hidden
                  className="shrink-0 text-muted transition group-hover:translate-x-0.5 rtl:-scale-x-100 rtl:group-hover:-translate-x-0.5"
                >
                  <path d="M6 3.5l4.5 4.5L6 12.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              )}
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}

function RiskAhead({ data }: { data: Overview["risk_ahead"] }) {
  const { t } = useTranslation();
  const keys = [...RISK_KEYS, "unchecked"] as const;
  const total = keys.reduce((n, k) => n + data[k], 0);
  if (total === 0) return null;
  const color = (k: (typeof keys)[number]) => (k === "unchecked" ? UNKNOWN_COLOR : RISK[k].color);
  const label = (k: (typeof keys)[number]) => (k === "unchecked" ? t("overview.unchecked") : t(`risk.${k}`));
  return (
    <div>
      <div
        className="flex h-2 gap-[2px] overflow-hidden rounded-full bg-sand"
        role="img"
        aria-label={t("overview.riskAhead")}
      >
        {keys.map((k) =>
          data[k] > 0 ? <span key={k} style={{ flexGrow: data[k], background: color(k) }} title={label(k)} /> : null,
        )}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-[13px] text-ink-2">
        {keys.map((k) =>
          data[k] > 0 ? (
            <li key={k} className="inline-flex items-center gap-1.5 tabular-nums">
              <Swatch color={color(k)} />
              {label(k)} <span className="font-medium text-ink">{data[k]}</span>
            </li>
          ) : null,
        )}
      </ul>
    </div>
  );
}

function TripLine({ trip, detail }: { trip: Trip; detail?: "risk" | "time" }) {
  const { t } = useTranslation();
  const watch = trip.summary?.watch;
  const level = watch?.level ?? null;
  return (
    <Link
      to={tripHref(trip.reference, trip.origin.label)}
      className="flex items-start gap-3 px-4 py-3 transition hover:bg-sand/60"
    >
      <span className="mt-1.5">
        <Swatch color={level == null ? UNKNOWN_COLOR : RISK[levelKey(level)].color} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14px] font-medium">
          <Lane from={shortPlace(trip.origin.label)} to={shortPlace(trip.destination.label)} />
        </span>
        <span className="block truncate text-[12.5px] text-muted">
          {[trip.reference, trip.vehicle_registration, trip.driver_name].filter(Boolean).join(" · ")}
        </span>
        {detail === "risk" && watch && (
          <span className="mt-0.5 block text-pretty text-[12.5px] text-ink-2">{watchText(watch, t)}</span>
        )}
      </span>
      <span className="shrink-0 text-end text-[12.5px] tabular-nums text-ink-2">
        {trip.status === "in_progress" ? (
          <Badge tone="blue">{t("trips.status.in_progress")}</Badge>
        ) : (
          <>
            <span className="block">{dayLabel(trip.departure)}</span>
            <span className="block text-muted">{clock(trip.departure)}</span>
          </>
        )}
      </span>
    </Link>
  );
}

function ListCard({
  title,
  trips,
  empty,
  detail,
  more,
}: {
  title: string;
  trips: Trip[];
  empty: string;
  detail?: "risk" | "time";
  more?: { href: string; label: string };
}) {
  return (
    <section className="overflow-hidden rounded-2xl border border-line bg-card shadow-card">
      <header className="flex items-baseline justify-between gap-3 border-b border-line px-4 py-3">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        {more && (
          <Link to={more.href} className="text-[13px] font-medium text-accent hover:underline">
            {more.label}
          </Link>
        )}
      </header>
      {trips.length === 0 ? (
        <p className="px-4 py-6 text-[13.5px] text-muted">{empty}</p>
      ) : (
        <ul className="[&>li+li]:border-t [&>li+li]:border-line">
          {trips.map((trip) => (
            <li key={trip.id}>
              <TripLine trip={trip} detail={detail} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function OverviewPage() {
  const { t } = useTranslation();
  const { can } = useSession();
  const overview = useOrgData((org, signal) => fleetApi.overview(org, BROWSER_TZ, signal));
  const [closures, setClosures] = useState<MapClosure[]>([]);
  const { reload } = overview;

  // The page is meant to stay open on a dispatcher's screen: keep it current.
  useEffect(() => {
    const id = window.setInterval(() => document.visibilityState === "visible" && reload(), REFRESH_MS);
    return () => window.clearInterval(id);
  }, [reload]);

  useEffect(() => {
    const ctrl = new AbortController();
    api.closures(ctrl.signal).then(setClosures, () => setClosures([]));
    return () => ctrl.abort();
  }, []);

  const data = overview.data;
  const openPin = (pin: MapPin) => navigate(tripHref(pin.reference, pin.origin_label));
  const canApprove = can("trips.approve");

  return (
    <FleetLayout>
      <PageHeader title={t("overview.title")} subtitle={t("overview.subtitle")} />
      {overview.error && (
        <div className="mb-4">
          <Notice tone="error">{overview.error}</Notice>
        </div>
      )}
      {!data && !overview.error && <SkeletonRows rows={5} />}
      {data && (
        <div className="flex flex-col gap-5">
          <GetStarted done={data.setup} />
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat value={data.counts.on_road} label={t("overview.onRoad")} href="/fleet/trips?status=in_progress" />
            <Stat value={data.counts.leaving_today} label={t("overview.leavingToday")} />
            <Stat value={data.counts.attention} label={t("overview.attention")} tone="alert" />
            {data.counts.awaiting_approval > 0 || canApprove ? (
              <Stat
                value={data.counts.awaiting_approval}
                label={t("overview.awaitingApproval")}
                href="/fleet/trips?approval=pending"
              />
            ) : (
              <Stat value={data.counts.finished_today} label={t("overview.finishedToday")} />
            )}
          </div>

          <section className="overflow-hidden rounded-2xl border border-line bg-card shadow-card">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-4 py-3">
              <h2 className="text-[15px] font-semibold">{t("overview.riskAhead")}</h2>
              <span className="text-[12.5px] text-muted">{t("overview.next48h")}</span>
            </div>
            <div className="px-4 pt-3 pb-4">
              {data.map.length === 0 ? (
                <p className="text-[13.5px] text-muted">{t("overview.noActive")}</p>
              ) : (
                <RiskAhead data={data.risk_ahead} />
              )}
            </div>
            <div className="h-[340px] border-t border-line bg-sand md:h-[400px]">
              <Suspense fallback={null}>
                <FleetMap pins={data.map} closures={closures} onOpen={openPin} />
              </Suspense>
            </div>
            <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-line px-4 py-2.5 text-[12px] text-muted">
              <span>{t("overview.mapHint")}</span>
              {closures.length > 0 && (
                <span className="inline-flex items-center gap-1.5">
                  <span className="inline-block size-2.5 rounded-full border-2 border-[#c9302c]" aria-hidden />
                  {t("overview.closuresInForce", { count: closures.length })}
                </span>
              )}
              {data.truncated && <span>{t("overview.truncated")}</span>}
            </p>
          </section>

          {canApprove && data.approvals.length > 0 && (
            <ListCard
              title={t("overview.approvals")}
              trips={data.approvals}
              empty=""
              detail="risk"
              more={{ href: "/fleet/trips?approval=pending", label: t("overview.reviewAll") }}
            />
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            <ListCard
              title={t("overview.needsAttention")}
              trips={data.attention}
              empty={t("overview.allClear")}
              detail="risk"
            />
            <ListCard
              title={t("overview.nextDepartures")}
              trips={data.next_departures}
              empty={t("overview.noDepartures")}
              more={{ href: "/fleet/trips", label: t("overview.allTrips") }}
            />
          </div>
        </div>
      )}
    </FleetLayout>
  );
}
