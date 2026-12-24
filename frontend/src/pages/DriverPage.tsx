/**
 * The driver's screen: today's trips, the risk on the road ahead in plain
 * words, and two big buttons. Built for a phone in a cab, often on a weak
 * signal: the last trips loaded stay readable offline.
 */
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { AccountMenu, Brand } from "../components/Chrome";
import { Notice } from "../components/kit";
import { LanguageSwitcher } from "../components/LanguageSwitcher";
import { PushControl } from "../components/PushControl";
import { RoadReportPanel } from "../components/RoadReport";
import { Lane, Spinner } from "../components/ui";
import { levelKey, watchText } from "../lib/alerts";
import { type Trip, fleetApi } from "../lib/fleet";
import { RISK, ago, dateTime, duration, km, shortPlace } from "../lib/format";
import { Link } from "../lib/Link";
import { navigate } from "../lib/router";
import { useSession } from "../lib/useSession";
import { plannerLink } from "./fleet/route";

const CACHE_PREFIX = "lanecast:driver:";

interface Cached {
  at: string;
  trips: Trip[];
}

function readCache(key: string): Cached | null {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as Cached) : null;
  } catch {
    return null;
  }
}

function RiskPanel({ trip }: { trip: Trip }) {
  const { t } = useTranslation();
  const s = trip.summary;
  if (!s || !s.route) {
    return (
      <div className="rounded-2xl bg-sand px-4 py-3.5 text-[15px] text-ink-2">
        {s ? t("driverApp.noRoute") : t("driverApp.notChecked")}
      </div>
    );
  }
  const level = s.watch?.level ?? s.route.max_level;
  const key = levelKey(level);
  const detail = level > 0 ? watchText(s.watch, t) : "";
  return (
    <div
      className="rounded-2xl px-4 py-3.5"
      style={{ background: `color-mix(in srgb, ${RISK[key].color} 14%, var(--color-card))` }}
    >
      <p className="flex items-center gap-2 text-[17px] font-semibold">
        <span aria-hidden className="size-3 rounded-full" style={{ background: RISK[key].color }} />
        {t("driverApp.riskAhead", { level: t(`risk.${key}`) })}
      </p>
      <p className="mt-1 text-[15px] leading-relaxed text-ink">{t(`driverApp.advice.${key}`)}</p>
      {detail && <p className="mt-1 text-[14px] text-ink-2">{detail}</p>}
    </div>
  );
}

function TripCard({ trip, busy, onStep }: { trip: Trip; busy: boolean; onStep: (trip: Trip) => void }) {
  const { t } = useTranslation();
  const { active } = useSession();
  const started = trip.status === "in_progress";
  // With safety approvals on, a trip waits for its weather check, and a risky one for the safety officer.
  const approvalsOn = (active?.organization.approval_from ?? 0) > 0;
  const held =
    !started &&
    (trip.approval === "pending" || trip.approval === "rejected" || (approvalsOn && trip.summary === null));
  // Arriving can't be undone, so it takes a second, deliberate tap (no browser dialog).
  const [confirming, setConfirming] = useState(false);
  useEffect(() => {
    if (!confirming) return;
    const id = window.setTimeout(() => setConfirming(false), 8000);
    return () => window.clearTimeout(id);
  }, [confirming]);
  const primary =
    "flex h-14 items-center justify-center gap-2 rounded-full text-[17px] font-semibold text-white transition active:scale-[0.99] disabled:opacity-60";
  return (
    <li className="overflow-hidden rounded-3xl border border-line bg-card shadow-card">
      <div className="flex flex-col gap-4 p-5">
        <div>
          <p className="text-[13px] font-medium text-muted">
            {started ? t("trips.status.in_progress") : dateTime(trip.departure)}
          </p>
          <h2 className="mt-1 font-display text-[22px] font-semibold leading-tight">
            <Lane from={shortPlace(trip.origin.label)} to={shortPlace(trip.destination.label)} />
          </h2>
          <p className="mt-1 text-[14px] text-ink-2">
            <bdi dir="ltr">{trip.vehicle_registration}</bdi>
            {trip.summary?.route && (
              <>
                {" · "}
                <bdi>
                  {km(trip.summary.route.distance_km)} · {duration(trip.summary.route.duration_hours)}
                </bdi>
              </>
            )}
            {trip.reference && (
              <>
                {" · "}
                <bdi>{trip.reference}</bdi>
              </>
            )}
          </p>
        </div>
        <RiskPanel trip={trip} />
        {trip.planned_at && (
          <p className="text-[13px] text-muted">{t("trips.checked", { when: ago(trip.planned_at) })}</p>
        )}
        <div className="flex flex-col gap-2.5">
          {confirming ? (
            <div role="group" aria-label={t("driverApp.confirmArrived")} className="flex flex-col gap-2.5">
              <p className="text-center text-[15px] font-medium text-ink">{t("driverApp.confirmArrived")}</p>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => setConfirming(false)}
                  className="flex h-14 items-center justify-center rounded-full border border-line-2 text-[17px] font-medium text-ink transition hover:bg-hover"
                >
                  {t("common.cancel")}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  autoFocus
                  onClick={() => {
                    setConfirming(false);
                    onStep(trip);
                  }}
                  className={`${primary} bg-accent hover:bg-accent-hover`}
                >
                  {t("driverApp.yesArrived")}
                </button>
              </div>
            </div>
          ) : held ? (
            <p
              role="status"
              className={`rounded-2xl px-4 py-3.5 text-center text-[15px] font-medium ${
                trip.approval === "rejected" ? "bg-alert text-alert-ink" : "bg-amber-soft text-ink"
              }`}
            >
              {trip.approval === "rejected"
                ? t("driverApp.notApproved")
                : trip.approval === "pending"
                  ? t("driverApp.waitingApproval")
                  : t("driverApp.notChecked")}
              {trip.approval === "rejected" && trip.approval_note && (
                <span className="mt-1 block text-[14px] font-normal">“{trip.approval_note}”</span>
              )}
            </p>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => (started ? setConfirming(true) : onStep(trip))}
              className={`${primary} bg-accent hover:bg-accent-hover`}
            >
              {busy && <Spinner light />}
              {started ? t("driverApp.arrived") : t("driverApp.start")}
            </button>
          )}
          <Link
            to={plannerLink(trip, undefined, trip.departure)}
            className="flex h-12 items-center justify-center rounded-full border border-line-2 text-[15px] font-medium text-ink transition hover:bg-hover"
          >
            {t("driverApp.map")}
          </Link>
          {started && active && <RoadReportPanel orgId={active.organization.id} trip={trip} />}
        </div>
      </div>
    </li>
  );
}

export function DriverPage() {
  const { t } = useTranslation();
  const { status, user, active, can } = useSession();
  const orgId = active?.organization.id;
  const cacheKey = user && orgId ? `${CACHE_PREFIX}${user.id}:${orgId}` : null;
  const [trips, setTrips] = useState<Trip[] | null>(null);
  const [offlineSince, setOfflineSince] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    if (status === "ready" && !user) navigate("/login?next=%2Fdriver", { replace: true });
  }, [status, user]);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (!orgId || !cacheKey) return;
      try {
        const page = await fleetApi.trips.page(orgId, "?status=planned,in_progress&page_size=20", signal);
        // On the road first, then by departure.
        const list = [...page.results].sort(
          (a, b) =>
            Number(b.status === "in_progress") - Number(a.status === "in_progress") ||
            a.departure.localeCompare(b.departure),
        );
        setTrips(list);
        setOfflineSince(null);
        try {
          localStorage.setItem(cacheKey, JSON.stringify({ at: new Date().toISOString(), trips: list }));
        } catch {
          // storage full or blocked: the screen still works, just not offline
        }
      } catch (e) {
        if ((e as Error).name === "AbortError") return;
        const cached = readCache(cacheKey);
        if (cached) {
          setTrips(cached.trips);
          setOfflineSince(cached.at);
        } else {
          setError((e as Error).message);
        }
      }
    },
    [orgId, cacheKey],
  );

  useEffect(() => {
    const ctrl = new AbortController();
    void load(ctrl.signal);
    const again = () => document.visibilityState === "visible" && void load();
    document.addEventListener("visibilitychange", again);
    window.addEventListener("online", again);
    return () => {
      ctrl.abort();
      document.removeEventListener("visibilitychange", again);
      window.removeEventListener("online", again);
    };
  }, [load]);

  const step = async (trip: Trip) => {
    if (!orgId) return;
    const next = trip.status === "planned" ? "in_progress" : "completed";
    setBusyId(trip.id);
    setError(null);
    try {
      await fleetApi.trips.progress(orgId, trip.id, next);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  };

  const allowed = can("trips.drive") || can("trips.manage");
  return (
    <div className="min-h-dvh bg-paper font-sans text-ink antialiased">
      <header className="sticky top-0 z-20 border-b border-line bg-panel/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-xl items-center gap-3 px-4">
          <Brand />
          <div className="ms-auto flex items-center gap-2">
            <LanguageSwitcher />
            <AccountMenu />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-xl px-4 pb-16 pt-6">
        <h1 className="font-display text-[30px] font-semibold leading-tight">{t("driverApp.title")}</h1>
        <p className="mt-1 text-[15px] text-muted">
          {user?.full_name.trim()
            ? t("driverApp.hello", { name: user.full_name.trim().split(/\s+/)[0] })
            : t("driverApp.helloAnon")}
        </p>

        <div className="mt-5 flex flex-col gap-4">
          {offlineSince && <Notice>{t("driverApp.offline", { when: ago(offlineSince) })}</Notice>}
          {active && allowed && !offlineSince && <PushControl variant="driver" />}
          {error && <Notice tone="error">{error}</Notice>}
          {status === "ready" && user && !active && <Notice>{t("driverApp.noFleet")}</Notice>}
          {active && !allowed && <Notice>{t("driverApp.notDriver")}</Notice>}
          {active && allowed && trips === null && !error && (
            <div className="grid place-items-center py-16">
              <Spinner />
            </div>
          )}
          {trips?.length === 0 && (
            <div className="rounded-3xl border border-line bg-card px-6 py-14 text-center">
              <p className="text-[17px] font-semibold">{t("driverApp.emptyTitle")}</p>
              <p className="mt-1 text-[15px] text-muted">{t("driverApp.emptyBody")}</p>
            </div>
          )}
          {trips && trips.length > 0 && (
            <ul className="flex flex-col gap-4">
              {trips.map((trip) => (
                <TripCard key={trip.id} trip={trip} busy={busyId === trip.id} onStep={step} />
              ))}
            </ul>
          )}
          <p className="px-1 text-[13px] leading-relaxed text-muted">{t("advisory.driver")}</p>
        </div>
      </main>
    </div>
  );
}
