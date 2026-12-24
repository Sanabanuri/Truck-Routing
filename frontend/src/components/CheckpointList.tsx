import { memo } from "react";
import { useTranslation } from "react-i18next";
import { RISK, UNKNOWN_COLOR, duration, num, when } from "../lib/format";
import { reason } from "../lib/risk";
import type { Checkpoint, Route, Stop } from "../types";

interface Props {
  route: Route;
  activeIndex: number | null;
  onHover: (index: number | null) => void;
  onFocus: (cp: Checkpoint) => void;
}

type Row = { type: "cp"; cp: Checkpoint } | { type: "stop"; stop: Stop };

const rowCls = "relative grid grid-cols-[40px_24px_1fr] items-start rounded-[7px] py-[7px] pe-1.5";
const kmCls = "pe-1.5 text-end font-display text-[13px] font-semibold leading-[18px] text-muted tabular-nums";
const smallUnit = "me-1 text-[10.5px] text-muted";

export const CheckpointList = memo(function CheckpointList({ route, activeIndex, onHover, onFocus }: Props) {
  const { t } = useTranslation();
  const kmOf = (r: Row) => (r.type === "cp" ? r.cp.km : r.stop.km);
  const rows: Row[] = [
    ...route.checkpoints.map((cp) => ({ type: "cp" as const, cp })),
    ...route.stops.map((stop) => ({ type: "stop" as const, stop })),
  ].sort((a, b) => kmOf(a) - kmOf(b) || (a.type === "stop" ? 1 : -1));

  return (
    <>
      <ol
        className="relative m-0 list-none pt-1 before:absolute before:bottom-3.5 before:start-[51px] before:top-3.5 before:w-0.5 before:bg-line"
        onMouseLeave={() => onHover(null)}
      >
        {rows.map((row) => {
          if (row.type === "stop") {
            const s = row.stop;
            return (
              <li key={`s-${s.kind}-${s.km}`} className={`${rowCls} items-center text-[12.5px] text-ink-2`}>
                <span className={kmCls}>{num(s.km)}</span>
                <span aria-hidden className="z-10 grid size-[18px] place-items-center justify-self-center rounded bg-ink text-[10px] text-on-ink">
                  {s.kind === "rest" ? "◐" : "‖"}
                </span>
                <span>
                  {t(s.kind === "rest" ? "checkpoints.rest" : "checkpoints.break", { d: duration(s.hours) })} · {when(s.arrive, s.tz)}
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
              <span className={kmCls}>{num(cp.km)}</span>
              <span className="z-10 mt-1 size-[11px] justify-self-center rounded-full border-2 border-panel ring-1 ring-black/10" style={{ background: color }} />
              <div className="min-w-0">
                <div className="flex justify-between gap-2">
                  <span className="font-medium">{when(cp.eta, cp.tz)}</span>
                  <span className="text-[12.5px] font-semibold" style={{ color }}>
                    {cp.risk ? t(`risk.${cp.risk.key}`) : "—"}
                  </span>
                </div>
                <div className="flex justify-between gap-2 text-xs text-muted">
                  <span className="truncate">
                    {reason(cp)}
                    {cp.confidence === "low" && (
                      <span className="text-alert-ink"> · {t("confidence.unsure")}</span>
                    )}
                  </span>
                  {w && (
                    <span className="whitespace-nowrap text-ink-2 tabular-nums" dir="ltr">
                      {num(w.wind_kmh)}
                      <small className={smallUnit}>km/h</small>
                      {w.temp_c != null && (
                        <>
                          {num(w.temp_c)}
                          <small className={smallUnit}>°C</small>
                        </>
                      )}
                      {w.visibility_m != null && w.visibility_m < 10_000 && (
                        <>
                          {w.visibility_m >= 1000 ? num(w.visibility_m / 1000, 1) : num(w.visibility_m)}
                          <small className={smallUnit}>{w.visibility_m >= 1000 ? "km vis" : "m vis"}</small>
                        </>
                      )}
                      {w.rain_mm_hr > 0 && (
                        <>
                          {num(w.rain_mm_hr, 1)}
                          <small className="text-[10.5px] text-muted">mm</small>
                        </>
                      )}
                    </span>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      <p className="mt-1.5 text-[11.5px] text-muted">{t("checkpoints.localTimes")}</p>
    </>
  );
});
