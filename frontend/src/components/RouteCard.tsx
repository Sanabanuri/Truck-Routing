import { RISK, RISK_KEYS, clock, duration, miles, when } from "../lib/format";
import type { Route } from "../types";
import { Shield } from "./Shield";
import { Swatch } from "./ui";

interface Props {
  route: Route;
  rank: number;
  recommended: boolean;
  whyNot?: string;
  selected: boolean;
  onSelect: () => void;
  onHover: (hovering: boolean) => void;
}

export function RiskBar({ route }: { route: Route }) {
  const total = route.distance_mi || 1;
  const mb = route.summary.miles_by_level;
  return (
    <div
      role="img"
      aria-label={RISK_KEYS.map((k) => `${RISK[k].label} ${Math.round(mb[k])} miles`).join(", ")}
      className="flex h-[7px] gap-[1.5px] overflow-hidden rounded bg-sand"
    >
      {RISK_KEYS.map((k) =>
        mb[k] > 0 ? (
          <span key={k} className="min-w-[3px]" style={{ flexGrow: mb[k] / total, background: RISK[k].color }} title={`${RISK[k].label}: ${miles(mb[k])}`} />
        ) : null,
      )}
      {route.summary.unknown_mi > 0 && (
        <span
          className="min-w-[3px] bg-[repeating-linear-gradient(45deg,#cfc8b8_0_3px,#ebe7dc_3px_6px)]"
          style={{ flexGrow: route.summary.unknown_mi / total }}
          title="No forecast"
        />
      )}
    </div>
  );
}

function Stat({ value, note }: { value: string; note: string }) {
  return (
    <div>
      <strong className="block font-display text-[19px] font-semibold leading-tight tabular-nums">{value}</strong>
      <span className="text-xs text-muted">{note}</span>
    </div>
  );
}

export function RouteCard({ route, rank, recommended, whyNot, selected, onSelect, onHover }: Props) {
  const mb = route.summary.miles_by_level;
  const exposures = (["no_travel", "severe", "high", "moderate"] as const).filter((k) => mb[k] >= 0.5);
  const stops = route.stops.length;
  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      aria-pressed={selected}
      className={`group block w-full rounded-[10px] border bg-card px-3.5 py-3 text-left shadow-card transition hover:-translate-y-px ${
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
        <div className="flex min-w-0 flex-1 items-center gap-[3px] overflow-hidden">
          {route.roads.length ? route.roads.slice(0, 3).map((r) => <Shield key={r} road={r} />) : <span className="text-muted">Local roads</span>}
        </div>
        {recommended ? (
          <span className="shrink-0 rounded-[5px] bg-sign-soft px-2 py-0.5 text-[11.5px] font-semibold uppercase tracking-wider text-sign">
            Recommended
          </span>
        ) : (
          <span className="font-display font-semibold text-muted">#{rank}</span>
        )}
      </div>

      <div className="my-2.5 grid grid-cols-[1.1fr_1fr_1fr] gap-2">
        <Stat value={duration(route.duration_hours)} note={stops ? `incl. ${stops} stop${stops > 1 ? "s" : ""}` : "door to door"} />
        <Stat value={miles(route.distance_mi)} note={`${duration(route.driving_hours)} driving`} />
        <Stat value={clock(route.arrival)} note={`arrive ${when(route.arrival).split(" ")[0]}`} />
      </div>

      <RiskBar route={route} />
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-ink-2">
        {exposures.length === 0 ? (
          <span className="font-medium text-sign">Low risk the whole way</span>
        ) : (
          exposures.map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5 tabular-nums">
              <Swatch color={RISK[k].color} />
              {miles(mb[k])} {RISK[k].label}
            </span>
          ))
        )}
        {route.summary.avg_risk != null && <span className="ml-auto tabular-nums text-muted">avg {route.summary.avg_risk.toFixed(2)}</span>}
      </div>
      {whyNot && <p className="mt-2 border-t border-dashed border-line pt-2 text-[12.5px] text-ink-2">{whyNot}</p>}
    </button>
  );
}
