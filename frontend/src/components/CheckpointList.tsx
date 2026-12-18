import { memo } from "react";
import { RISK, UNKNOWN_COLOR, when } from "../lib/format";
import type { Checkpoint, Route, Stop } from "../types";

interface Props {
  route: Route;
  activeIndex: number | null;
  onHover: (index: number | null) => void;
  onFocus: (cp: Checkpoint) => void;
}

type Row = { type: "cp"; cp: Checkpoint } | { type: "stop"; stop: Stop };

function reason(cp: Checkpoint): string {
  const r = cp.risk;
  const w = cp.weather;
  if (!r || !w) return "Beyond forecast range";
  if (r.level === 0) return w.summary;
  return r.drivers
    .map((d) =>
      d === "wind"
        ? `Wind ${Math.round(w.wind_mph)} mph${r.load_adjusted ? " + load" : ""}`
        : d === "rain"
          ? `Rain ${w.rain_in_hr.toFixed(2)} in/hr`
          : `Snow ${w.snow_in_hr.toFixed(1)} in/hr`,
    )
    .join(" · ");
}

const rowCls = "relative grid grid-cols-[34px_24px_1fr] items-start rounded-[7px] py-[7px] pr-1.5";
const mileCls = "pr-1.5 text-right font-display text-[13px] font-semibold leading-[18px] text-muted tabular-nums";

export const CheckpointList = memo(function CheckpointList({ route, activeIndex, onHover, onFocus }: Props) {
  const mileOf = (r: Row) => (r.type === "cp" ? r.cp.mile : r.stop.mile);
  const rows: Row[] = [
    ...route.checkpoints.map((cp) => ({ type: "cp" as const, cp })),
    ...route.stops.map((stop) => ({ type: "stop" as const, stop })),
  ].sort((a, b) => mileOf(a) - mileOf(b) || (a.type === "stop" ? 1 : -1));

  return (
    <ol
      className="relative m-0 list-none pt-1 before:absolute before:bottom-3.5 before:left-[45px] before:top-3.5 before:w-0.5 before:bg-line"
      onMouseLeave={() => onHover(null)}
    >
      {rows.map((row) => {
        if (row.type === "stop") {
          const s = row.stop;
          return (
            <li key={`s-${s.kind}-${s.mile}`} className={`${rowCls} items-center text-[12.5px] text-ink-2`}>
              <span className={mileCls}>{Math.round(s.mile)}</span>
              <span aria-hidden className="z-10 grid size-[18px] place-items-center justify-self-center rounded bg-ink text-[10px] text-on-ink">
                {s.kind === "rest" ? "◐" : "‖"}
              </span>
              <span>
                {s.kind === "rest" ? "10 h rest" : "30 min break"} · {when(s.arrive)}
              </span>
            </li>
          );
        }
        const cp = row.cp;
        const color = cp.risk ? RISK[cp.risk.key].color : UNKNOWN_COLOR;
        const w = cp.weather;
        return (
          <li
            key={cp.index}
            className={`${rowCls} cursor-pointer transition-colors hover:bg-hover ${activeIndex === cp.index ? "bg-hover" : ""}`}
            onMouseEnter={() => onHover(cp.index)}
            onClick={() => onFocus(cp)}
          >
            <span className={mileCls}>{Math.round(cp.mile)}</span>
            <span className="z-10 mt-1 size-[11px] justify-self-center rounded-full border-2 border-panel ring-1 ring-black/10" style={{ background: color }} />
            <div className="min-w-0">
              <div className="flex justify-between gap-2">
                <span className="font-medium">{when(cp.eta)}</span>
                <span className="text-[12.5px] font-semibold" style={{ color }}>
                  {cp.risk?.label ?? "—"}
                </span>
              </div>
              <div className="flex justify-between gap-2 text-xs text-muted">
                <span className="truncate">{reason(cp)}</span>
                {w && (
                  <span className="whitespace-nowrap text-ink-2 tabular-nums">
                    {Math.round(w.wind_mph)}
                    <small className="mr-1 text-[10.5px] text-muted">mph</small>
                    {w.rain_in_hr.toFixed(2)}
                    <small className="mr-1 text-[10.5px] text-muted">in rain</small>
                    {w.snow_in_hr.toFixed(1)}
                    <small className="text-[10.5px] text-muted">in snow</small>
                  </span>
                )}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
});
