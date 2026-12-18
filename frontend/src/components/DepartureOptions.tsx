import { LEVEL_COLORS, UNKNOWN_COLOR, when } from "../lib/format";
import type { DepartureOption } from "../types";

interface Props {
  options: DepartureOption[];
  onPick: (departureIso: string) => void;
  disabled: boolean;
}

function score(o: DepartureOption): number[] {
  const m = o.miles_by_level;
  return [o.safe ? 0 : 1, Math.round(m.severe), Math.round(m.high), o.offset_hours];
}

function label(o: DepartureOption): string {
  if (o.max_level == null) return "No forecast";
  const m = o.miles_by_level;
  if (!o.safe) return `${Math.round(m.no_travel)} mi No Travel`;
  if (m.severe >= 0.5) return `${Math.round(m.severe)} mi Severe`;
  if (m.high >= 0.5) return `${Math.round(m.high)} mi High`;
  if (m.moderate >= 0.5) return `${Math.round(m.moderate)} mi Moderate`;
  return "All Low";
}

/** "When should I leave?" The same routes re-scored for later departures. */
export function DepartureOptions({ options, onPick, disabled }: Props) {
  if (options.length < 2) return null;
  const best = [...options].sort((a, b) => {
    const x = score(a);
    const y = score(b);
    for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i];
    return 0;
  })[0];
  const nowIsBest = best.offset_hours === 0;

  return (
    <div className="mt-3 rounded-[10px] border border-line bg-card p-3 shadow-card">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="font-display text-[15px] font-semibold">When to leave</h3>
        <span className="text-xs text-muted">
          {nowIsBest ? "Your planned time is already the safest" : `Safer if you leave ${when(best.departure)}`}
        </span>
      </div>
      <div className="mt-2.5 grid grid-cols-5 gap-1.5">
        {options.map((o) => {
          const color = o.max_level == null ? UNKNOWN_COLOR : LEVEL_COLORS[o.max_level];
          const isBest = o === best;
          const current = o.offset_hours === 0;
          return (
            <button
              key={o.offset_hours}
              type="button"
              disabled={disabled || current}
              onClick={() => onPick(o.departure)}
              title={`${when(o.departure)} · ${o.route_name} · ${label(o)}${o.complete ? "" : " (partly beyond forecast)"}`}
              className={`group relative flex flex-col items-start rounded-lg border px-2 pb-1.5 pt-2 text-left transition ${
                current ? "cursor-default border-ink bg-sand/60" : "border-line hover:-translate-y-px hover:border-ink-2 hover:shadow-card"
              } disabled:opacity-100`}
            >
              {isBest && !current && (
                <span className="absolute -top-2 right-1 rounded bg-sign px-1 text-[9.5px] font-semibold uppercase tracking-wide text-white">Best</span>
              )}
              <span className="h-1 w-full rounded-full" style={{ background: color }} />
              <span className="mt-1.5 font-display text-[13px] font-semibold leading-none">{current ? "Planned" : `+${o.offset_hours} h`}</span>
              <span className="mt-1 text-[10.5px] leading-tight text-muted">{label(o)}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
