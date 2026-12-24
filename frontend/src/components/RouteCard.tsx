import { useTranslation } from "react-i18next";
import { RISK, RISK_KEYS, clock, duration, km, num, weekday, when } from "../lib/format";
import { FACTORS, whyNotText } from "../lib/risk";
import type { Recommendation, Route } from "../types";
import { Shield } from "./Shield";
import { Swatch } from "./ui";

interface Props {
  route: Route;
  rank: number;
  recommended: boolean;
  whyNot?: Recommendation["why_not"][string];
  selected: boolean;
  onSelect: () => void;
  onHover: (hovering: boolean) => void;
}

export function RiskBar({ route }: { route: Route }) {
  const { t } = useTranslation();
  const total = route.distance_km || 1;
  const kb = route.summary.km_by_level;
  return (
    <div
      role="img"
      aria-label={`${t("route.riskBar")}: ${RISK_KEYS.map((k) => `${t(`risk.${k}`)} ${km(kb[k])}`).join(", ")}`}
      className="flex h-[7px] gap-[1.5px] overflow-hidden rounded bg-sand"
    >
      {RISK_KEYS.map((k) =>
        kb[k] > 0 ? (
          <span key={k} className="min-w-[3px]" style={{ flexGrow: kb[k] / total, background: RISK[k].color }} title={`${t(`risk.${k}`)}: ${km(kb[k])}`} />
        ) : null,
      )}
      {route.summary.unknown_km > 0 && (
        <span
          className="min-w-[3px] bg-[repeating-linear-gradient(45deg,var(--color-line-2)_0_3px,var(--color-sand)_3px_6px)]"
          style={{ flexGrow: route.summary.unknown_km / total }}
          title={t("route.noForecast")}
        />
      )}
    </div>
  );
}

function Stat({ value, note }: { value: string; note: string }) {
  return (
    <div className="min-w-0">
      <strong className="block truncate font-display text-[19px] font-semibold leading-tight tabular-nums">{value}</strong>
      <span className="block truncate text-xs text-muted">{note}</span>
    </div>
  );
}

export function RouteCard({ route, rank, recommended, whyNot, selected, onSelect, onHover }: Props) {
  const { t } = useTranslation();
  const kb = route.summary.km_by_level;
  const exposures = (["no_travel", "severe", "high", "moderate"] as const).filter((k) => kb[k] >= 0.5);
  const hazards = FACTORS.filter((f) => (route.summary.hazard_km[f] ?? 0) >= 0.5);
  const stops = route.stops.length;
  const closures = route.summary.closures ?? [];
  const bans = route.summary.time_windows ?? [];
  const crossings = route.summary.borders ?? [];
  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      aria-pressed={selected}
      className={`group block w-full rounded-[10px] border bg-card px-3.5 py-3 text-start shadow-card transition hover:-translate-y-px ${
        selected ? "border-ink ring-1 ring-ink" : "border-line hover:border-line-2"
      }`}
    >
      <div className="flex items-center gap-2">
        <span
          className={`grid size-6 shrink-0 place-items-center rounded-md font-display text-[15px] font-bold ${
            selected ? "bg-ink text-on-ink" : "bg-sand"
          }`}
        >
          {route.name.slice(-1)}
        </span>
        <div className="flex min-w-0 flex-1 items-center gap-[3px] overflow-hidden" dir="ltr">
          {route.roads.length ? (
            route.roads.slice(0, 3).map((r) => <Shield key={r} road={r} />)
          ) : (
            <span className="text-muted">{t("route.localRoads")}</span>
          )}
        </div>
        {recommended ? (
          <span className="shrink-0 rounded-[5px] bg-sign-soft px-2 py-0.5 text-[12px] font-medium text-sign">
            {t("route.recommended")}
          </span>
        ) : (
          <span className="font-display font-semibold text-muted">#{rank}</span>
        )}
      </div>

      <div className="my-2.5 grid grid-cols-[1.1fr_1fr_1fr] gap-2">
        <Stat value={duration(route.duration_hours)} note={stops ? t("route.stops", { n: num(stops) }) : t("route.doorToDoor")} />
        <Stat value={km(route.distance_km)} note={t("route.driving", { d: duration(route.driving_hours) })} />
        <Stat value={clock(route.arrival, route.destination_tz)} note={t("route.arrive", { day: weekday(route.arrival, route.destination_tz) })} />
      </div>

      <RiskBar route={route} />
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-ink-2">
        {exposures.length === 0 ? (
          <span className="font-medium text-sign">{t("route.lowAllWay")}</span>
        ) : (
          exposures.map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5 tabular-nums">
              <Swatch color={RISK[k].color} />
              {km(kb[k])} {t(`risk.${k}`)}
            </span>
          ))
        )}
        {route.summary.avg_risk != null && (
          <span className="ms-auto tabular-nums text-muted">{t("route.avg", { v: num(route.summary.avg_risk, 2) })}</span>
        )}
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <span
          title={route.truck_aware ? t("route.truckAwareHint") : t("route.carRoutingHint")}
          className={`inline-flex items-center gap-1 rounded-full px-2 py-px text-[11px] font-semibold ${
            route.truck_aware ? "bg-sign-soft text-sign" : "bg-alert text-alert-ink"
          }`}
        >
          <svg viewBox="0 0 16 16" width="11" height="11" fill="currentColor" aria-hidden>
            <path d="M1 3.5A1.5 1.5 0 0 1 2.5 2h7A1.5 1.5 0 0 1 11 3.5V5h2.1a1.5 1.5 0 0 1 1.2.6l1.4 1.9c.2.3.3.6.3.9V11a1 1 0 0 1-1 1h-.6a2 2 0 0 1-3.8 0H6.4a2 2 0 0 1-3.8 0H2a1 1 0 0 1-1-1z" />
          </svg>
          {route.truck_aware ? t("route.truckAware") : t("route.carRouting")}
        </span>
        {route.summary.confidence && (
          <span
            title={t("confidence.hint")}
            className={`rounded-full px-2 py-px text-[11px] font-medium ${
              route.summary.confidence === "high"
                ? "border border-line-2 text-ink-2"
                : route.summary.confidence === "medium"
                  ? "bg-amber-soft text-ink"
                  : "bg-alert text-alert-ink"
            }`}
          >
            {t(`confidence.route.${route.summary.confidence}`)}
          </span>
        )}
        {hazards.map((f) => (
          <span key={f} className="rounded-full border border-line-2 px-2 py-px text-[11px] font-medium text-ink-2 tabular-nums">
            {t(`factors.${f}`)} · {km(route.summary.hazard_km[f] ?? 0)}
          </span>
        ))}
      </div>
      {closures.length > 0 && (
        <ul className="mt-2 space-y-1">
          {closures.map((c) => (
            <li
              key={c.id}
              className={`rounded-lg px-2.5 py-1.5 text-[12.5px] leading-snug ${
                c.kind === "closed" ? "bg-alert text-alert-ink" : "bg-sand text-ink-2"
              }`}
            >
              <strong className="font-semibold">{t(`closures.kind.${c.kind}`)}</strong>
              {" · "}
              {t("closures.atKm", { km: km(c.km) })}
              {" · "}
              {c.name}
              {c.note && <span className="block text-[12px] opacity-85">{c.note}</span>}
            </li>
          ))}
        </ul>
      )}
      {bans.length > 0 && (
        <ul className="mt-2 space-y-1">
          {bans.map((w) => (
            <li key={w.id} className="rounded-lg bg-amber-soft px-2.5 py-1.5 text-[12.5px] leading-snug text-ink">
              <strong className="font-semibold">{t("timeWindows.title")}</strong>
              {" · "}
              {w.name}
              <span className="block text-[12px] text-ink-2">
                {t(w.every_day ? "timeWindows.hoursDaily" : "timeWindows.hours", { hours: w.hours })}
                {" · "}
                {t("timeWindows.arrive", { when: when(w.at, w.tz) })}
              </span>
              {w.note && <span className="block text-[12px] text-ink-2">{w.note}</span>}
            </li>
          ))}
        </ul>
      )}
      {crossings.length > 0 && (
        <ul className="mt-2 space-y-1">
          {crossings.map((b) => (
            <li key={b.id} className="rounded-lg bg-sand px-2.5 py-1.5 text-[12.5px] leading-snug text-ink">
              <strong className="font-semibold">{t("borders.title")}</strong>
              {" · "}
              {b.name}
              <span className="block text-[12px] text-ink-2">
                {t(b.busy ? "borders.waitBusy" : "borders.wait", { wait: duration(b.wait_min / 60) })}
                {" · "}
                {t("borders.arrive", { when: when(b.at, b.tz) })}
              </span>
              {b.note && <span className="block text-[12px] text-ink-2">{b.note}</span>}
            </li>
          ))}
          <li className="px-0.5 text-[11.5px] text-muted">{t("borders.included")}</li>
        </ul>
      )}
      {whyNot && (
        <p className="mt-2 border-t border-dashed border-line pt-2 text-[12.5px] text-ink-2">{whyNotText(whyNot)}</p>
      )}
    </button>
  );
}
