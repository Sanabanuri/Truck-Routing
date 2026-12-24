import { useEffect, useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";
import { RISK, num, when } from "../lib/format";
import { truckAt } from "../lib/track";
import type { Route } from "../types";
import { Spinner, Toggle } from "./ui";

const TICK_STEPS = [6, 12, 24] as const;

interface Props {
  start: string; // departure = slider hour 0
  maxHours: number;
  hour: number;
  onHour: (h: number) => void;
  playing: boolean;
  onPlaying: (p: boolean) => void;
  route: Route | null;
  heatState: "idle" | "loading" | "ready" | "error";
  heatError: string | null;
  showHeatmap: boolean;
  onShowHeatmap: (v: boolean) => void;
}

const HOURS_PER_SECOND = 4;

export function ForecastDock(props: Props) {
  const { start, maxHours, hour, onHour, playing, onPlaying, route, heatState, heatError, showHeatmap, onShowHeatmap } = props;
  const { t, i18n } = useTranslation();
  const startMs = new Date(start).getTime();
  const hourRef = useRef(hour);
  hourRef.current = hour;

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    const step = (now: number) => {
      const next = hourRef.current + ((now - last) / 1000) * HOURS_PER_SECOND;
      last = now;
      if (next >= maxHours) {
        onHour(maxHours);
        onPlaying(false);
        return;
      }
      onHour(next);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, maxHours, onHour, onPlaying]);

  const ticks = useMemo(() => {
    // At most ~7 labels, so they never run into each other on a narrow dock.
    const step = TICK_STEPS.find((s) => maxHours / s <= 7) ?? TICK_STEPS[TICK_STEPS.length - 1];
    const out = [];
    for (let h = 0; h <= maxHours; h += step) out.push({ h, label: when(new Date(startMs + h * 3600_000)).replace(":00", "") });
    return out;
    // Labels are formatted in the UI language.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startMs, maxHours, i18n.resolvedLanguage]);

  const status = useMemo(() => {
    if (!route) return null;
    const pos = truckAt(route, hour);
    if (pos.state === "arrived") return { text: t("dock.arrived"), cp: null };
    const cp = route.checkpoints.reduce((best, c) =>
      Math.abs(c.hours_from_departure - hour) < Math.abs(best.hours_from_departure - hour) ? c : best,
    );
    return { text: pos.state === "stopped" ? t("dock.parked") : t("dock.near", { km: num(cp.km) }), cp };
  }, [route, hour, t]);

  const pct = (hour / maxHours) * 100;
  const tripPct = route ? Math.min(100, (route.duration_hours / maxHours) * 100) : 0;

  return (
    <section
      aria-label={t("dock.label")}
      className="absolute inset-x-2 bottom-2 mx-auto max-w-[880px] animate-rise rounded-xl bg-panel/95 px-2.5 pb-1.5 pt-2 shadow-float backdrop-blur md:inset-x-4 md:bottom-4 md:px-4 md:pb-2 md:pt-3"
    >
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => {
            if (!playing && hour >= maxHours) onHour(0);
            onPlaying(!playing);
          }}
          aria-label={playing ? t("dock.pause") : t("dock.play")}
          className="grid size-[34px] shrink-0 place-items-center rounded-full bg-ink fill-on-ink transition active:scale-95"
        >
          <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden className="rtl:-scale-x-100">
            {playing ? (
              <>
                <rect x="3" y="2" width="3.5" height="12" rx="1" />
                <rect x="9.5" y="2" width="3.5" height="12" rx="1" />
              </>
            ) : (
              <path d="M4 2.5v11a.7.7 0 0 0 1 .6l9-5.5a.7.7 0 0 0 0-1.2l-9-5.5a.7.7 0 0 0-1 .6z" />
            )}
          </svg>
        </button>
        <div className="flex min-w-[132px] flex-col">
          <strong className="font-display text-lg font-semibold leading-tight tabular-nums">{when(new Date(startMs + hour * 3600_000))}</strong>
          <span className="text-xs text-muted tabular-nums">{t("dock.fromDeparture", { h: num(Math.floor(hour)) })}</span>
        </div>
        {status && (
          <div className="hidden min-w-0 flex-1 items-center gap-1.5 overflow-hidden whitespace-nowrap text-[13px] text-ink-2 md:flex">
            <span aria-hidden className="size-3 shrink-0 rounded-[3px] border-2 border-ink bg-amber" />
            <span>{status.text}</span>
            {status.cp?.risk && <b style={{ color: RISK[status.cp.risk.key].color }}>{t(`risk.${status.cp.risk.key}`)}</b>}
          </div>
        )}
        <div className="ms-auto flex items-center gap-2 text-[13px]">
          {heatState === "loading" && <Spinner />}
          <Toggle checked={showHeatmap} onChange={onShowHeatmap}>
            {t("dock.heatmap")}
          </Toggle>
        </div>
      </div>

      {/* Time runs left to right in every language, like the map. */}
      <div className="relative mt-2 pb-[18px]" dir="ltr">
        {route && (
          <div
            className="pointer-events-none absolute left-0 top-1.5 h-1.5 rounded-[3px] bg-amber/45"
            style={{ width: `${tripPct}%` }}
            title={t("dock.yourTrip")}
          />
        )}
        <input
          type="range"
          min={0}
          max={maxHours}
          step={0.25}
          value={hour}
          onChange={(e) => {
            onPlaying(false);
            onHour(Number(e.target.value));
          }}
          aria-label={t("dock.hour")}
          aria-valuetext={when(new Date(startMs + hour * 3600_000))}
          className="timeline relative m-0 h-[18px] w-full cursor-pointer"
          style={{ ["--pct" as string]: `${pct}%` }}
        />
        <div aria-hidden className="absolute inset-x-[9px] bottom-0 h-3.5">
          {ticks.map((t, i) => (
            <span
              key={t.h}
              style={{ left: `${(t.h / maxHours) * 100}%` }}
              className={`absolute whitespace-nowrap text-[10.5px] text-muted tabular-nums ${
                i === 0 ? "" : i === ticks.length - 1 ? "-translate-x-full" : "-translate-x-1/2"
              } ${i % 2 ? "max-md:hidden" : ""}`}
            >
              {t.label}
            </span>
          ))}
        </div>
      </div>
      {heatState === "error" && <p className="mt-1 text-xs text-danger">{t("dock.heatError", { msg: heatError })}</p>}
    </section>
  );
}
