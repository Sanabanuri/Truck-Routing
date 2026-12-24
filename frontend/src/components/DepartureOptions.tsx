import { useTranslation } from "react-i18next";
import { LEVEL_COLORS, UNKNOWN_COLOR, km, num, routeName, when } from "../lib/format";
import type { BestDeparture, DepartureOption } from "../types";

interface Props {
  options: DepartureOption[];
  best: BestDeparture | null;
  tz?: string; // origin time zone: departures are clocked there
  onPick: (departureIso: string) => void;
  disabled: boolean;
}

/** "When should I leave?" The same routes re-scored for later departures. */
export function DepartureOptions({ options, best, tz, onPick, disabled }: Props) {
  const { t } = useTranslation();
  if (options.length < 2) return null;

  const label = (o: DepartureOption): string => {
    if (o.max_level == null) return t("departure.noForecast");
    const m = o.km_by_level;
    const at = (k: "no_travel" | "severe" | "high" | "moderate") =>
      t("departure.atLevel", { km: km(m[k]), level: t(`risk.${k}`) });
    if (!o.safe) return at("no_travel");
    if (m.severe >= 0.5) return at("severe");
    if (m.high >= 0.5) return at("high");
    if (m.moderate >= 0.5) return at("moderate");
    return t("departure.allLow");
  };

  const better = best?.improves_on_now ? best : null;

  return (
    <div className="mt-3 rounded-[10px] border border-line bg-card p-3 shadow-card">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="font-display text-[15px] font-semibold">{t("departure.title")}</h3>
        {!better && best && <span className="text-xs text-muted">{t("departure.nowBest")}</span>}
      </div>

      {better && (
        <div className="mt-2 flex items-center justify-between gap-3 rounded-lg bg-sign-soft px-3 py-2">
          <div className="min-w-0">
            <span className="block text-[13px] font-semibold text-sign">
              {t("departure.saferAt", { when: when(better.departure, tz) })}
            </span>
            <span className="block truncate text-xs text-ink-2">
              {routeName(better.route_name)} · {label(better)}
            </span>
          </div>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onPick(better.departure)}
            className="shrink-0 rounded-[7px] bg-sign px-3 py-1.5 text-[12.5px] font-semibold text-white transition hover:opacity-90 disabled:opacity-60"
          >
            {t("departure.useBest")}
          </button>
        </div>
      )}

      <div className="mt-2.5 grid grid-cols-5 gap-1.5">
        {options.map((o) => {
          const color = o.max_level == null ? UNKNOWN_COLOR : LEVEL_COLORS[o.max_level];
          const current = o.offset_hours === 0;
          const isBest = better?.offset_hours === o.offset_hours;
          return (
            <button
              key={o.offset_hours}
              type="button"
              disabled={disabled || current}
              onClick={() => onPick(o.departure)}
              title={`${when(o.departure, tz)} · ${routeName(o.route_name)} · ${label(o)}${o.complete ? "" : ` (${t("departure.partial")})`}`}
              className={`group relative flex flex-col items-start rounded-lg border px-2 pb-1.5 pt-2 text-start transition ${
                current ? "cursor-default border-ink bg-sand/60" : "border-line hover:-translate-y-px hover:border-ink-2 hover:shadow-card"
              } disabled:opacity-100`}
            >
              {isBest && (
                <span className="absolute -top-2 end-1 rounded bg-sign px-1 text-[9.5px] font-semibold uppercase tracking-wide text-white">
                  {t("departure.best")}
                </span>
              )}
              <span className="h-1 w-full rounded-full" style={{ background: color }} />
              <span className="mt-1.5 font-display text-[13px] font-semibold leading-none">
                {current ? t("departure.planned") : t("departure.later", { h: num(o.offset_hours) })}
              </span>
              <span className="mt-1 text-[10.5px] leading-tight text-muted">{label(o)}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
