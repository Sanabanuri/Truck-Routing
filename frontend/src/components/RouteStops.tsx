/**
 * Fuel stations, rest areas and weighbridges along the selected route, from OpenStreetMap.
 * Fetched after the plan, one route at a time; the plan never waits on it.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { km } from "../lib/format";
import { type RouteStopsState, STOP_COLORS } from "../lib/stops";
import type { RouteStopKind } from "../types";

function Dot({ kind }: { kind: RouteStopKind }) {
  return <span aria-hidden className="inline-block size-2 shrink-0 rounded-full" style={{ background: STOP_COLORS[kind] }} />;
}

export function StopsSummary({ stops }: { stops: RouteStopsState }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const { data, loading, failed, retry } = stops;
  const named = data?.stops.filter((s) => s.kind !== "fuel") ?? [];
  const gap = data?.longest_without_fuel_km ?? null;
  const longGap = gap != null && gap >= 150;

  return (
    <section aria-label={t("stops.title")} className="mt-5 rounded-xl border border-line bg-card px-3.5 py-3">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-[13.5px] font-semibold">{t("stops.title")}</h3>
        <span className="text-[11px] text-muted">{t("stops.source")}</span>
      </div>
      {loading && <p className="mt-1.5 text-[12.5px] text-muted">{t("stops.loading")}</p>}
      {failed && (
        <p className="mt-1.5 text-[12.5px] text-muted">
          {t("stops.failed")}{" "}
          <button type="button" onClick={retry} className="font-medium text-accent hover:underline">
            {t("stops.retry")}
          </button>
        </p>
      )}
      {data && (
        <>
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12.5px] text-ink-2">
            {(["fuel", "rest_area", "weighbridge"] as const).map((k) => (
              <li key={k} className="inline-flex items-center gap-1.5">
                <Dot kind={k} />
                {t(`stops.count.${k}`, { count: data.counts[k] })}
              </li>
            ))}
          </ul>
          {gap != null ? (
            <p className={`mt-1.5 text-[12.5px] ${longGap ? "font-medium text-ink" : "text-muted"}`}>
              {t("stops.longestGap", { km: km(gap) })}
            </p>
          ) : (
            <p className="mt-1.5 text-[12.5px] text-muted">{t("stops.partial")}</p>
          )}
          {named.length > 0 && (
            <>
              <button
                type="button"
                aria-expanded={open}
                onClick={() => setOpen((v) => !v)}
                className="mt-2 text-[12.5px] font-medium text-accent hover:underline"
              >
                {open ? t("stops.hide") : t("stops.show", { count: named.length })}
              </button>
              {open && (
                <ol className="mt-2 max-h-64 overflow-y-auto border-t border-line pt-1">
                  {named.map((s, i) => (
                    <li key={`${s.kind}-${s.km}-${i}`} className="flex items-center gap-2 py-1 text-[12.5px]">
                      <span className="w-16 shrink-0 tabular-nums text-muted">{km(s.km)}</span>
                      <Dot kind={s.kind} />
                      <span className="min-w-0 truncate">{s.name || t(`stops.kind.${s.kind}`)}</span>
                      {s.name && <span className="shrink-0 text-muted">· {t(`stops.kind.${s.kind}`)}</span>}
                    </li>
                  ))}
                </ol>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
