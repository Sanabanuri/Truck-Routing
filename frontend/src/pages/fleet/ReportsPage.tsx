import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Card, EmptyState, Notice, PageHeader, SkeletonRows } from "../../components/kit";
import { Swatch } from "../../components/ui";
import { type ReportSummary, TRIP_STATUSES, fleetApi } from "../../lib/fleet";
import { BROWSER_TZ, RISK, RISK_KEYS, UNKNOWN_COLOR, day, km, num } from "../../lib/format";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

const PRESETS = [7, 30, 90] as const;
const MAX_DAYS = 366;

/** YYYY-MM-DD in the browser's zone, which is also the zone the report is cut in. */
function isoDay(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${dd}`;
}

function daysBack(n: number): { from: string; to: string } {
  const to = new Date();
  const from = new Date(to);
  from.setDate(from.getDate() - (n - 1));
  return { from: isoDay(from), to: isoDay(to) };
}

function spanDays(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1;
}

function Tile({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="rounded-2xl border border-line bg-card p-4 shadow-card">
      <span className="block font-display text-[26px] font-semibold leading-none tabular-nums">{value}</span>
      <span className="mt-2 block text-[13px] text-ink-2">{label}</span>
      {note && <span className="mt-0.5 block text-[12px] text-muted">{note}</span>}
    </div>
  );
}

/** One horizontal bar per category, scaled to the largest. */
function Bars({ rows }: { rows: Array<{ key: string; label: string; value: number; color: string }> }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="flex flex-col gap-2.5">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(90px,140px)_1fr_auto] items-center gap-3 text-[13px]">
          <span className="inline-flex min-w-0 items-center gap-1.5 text-ink-2">
            <Swatch color={r.color} />
            <span className="truncate">{r.label}</span>
          </span>
          <span className="h-2 overflow-hidden rounded-full bg-sand">
            <span
              className="block h-full rounded-full"
              style={{ width: `${(r.value / max) * 100}%`, background: r.color, minWidth: r.value ? 4 : 0 }}
            />
          </span>
          <span className="w-10 text-end font-medium tabular-nums">{r.value}</span>
        </li>
      ))}
    </ul>
  );
}

function Summary({ data }: { data: ReportSummary }) {
  const { t, i18n } = useTranslation();
  const share = data.distance_km > 0 ? data.risky_km / data.distance_km : 0;
  const pct = new Intl.NumberFormat(i18n.language, { style: "percent", maximumFractionDigits: 1 }).format(share);
  const risks = [...RISK_KEYS, "unchecked"] as const;
  const STATUS_COLOR = { planned: "#8e8e93", in_progress: "#0066cc", completed: "#4f9a6c", cancelled: "#c7c7cc" };
  const decided = data.approvals.approved + data.approvals.rejected + data.approvals.pending;
  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Tile value={num(data.trips)} label={t("reports.trips")} />
        <Tile value={num(data.by_status.completed)} label={t("reports.completed")} />
        <Tile value={km(data.distance_km)} label={t("reports.distance")} />
        <Tile value={km(data.risky_km)} label={t("reports.risky")} note={t("reports.riskyShare", { pct })} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <h2 className="mb-4 text-[15px] font-semibold">{t("reports.byRisk")}</h2>
          <Bars
            rows={risks.map((k) => ({
              key: k,
              label: k === "unchecked" ? t("overview.unchecked") : t(`risk.${k}`),
              value: data.by_max_level[k],
              color: k === "unchecked" ? UNKNOWN_COLOR : RISK[k].color,
            }))}
          />
        </Card>
        <Card>
          <h2 className="mb-4 text-[15px] font-semibold">{t("reports.byStatus")}</h2>
          <Bars
            rows={TRIP_STATUSES.map((s) => ({
              key: s,
              label: t(`trips.status.${s}`),
              value: data.by_status[s],
              color: STATUS_COLOR[s],
            }))}
          />
          {decided > 0 && (
            <>
              <h3 className="mb-2 mt-6 text-[13px] font-semibold text-ink-2">{t("reports.approvals")}</h3>
              <p className="flex flex-wrap gap-x-5 gap-y-1 text-[13px] tabular-nums text-ink-2">
                <span>
                  {t("reports.approved")} <strong className="text-ink">{data.approvals.approved}</strong>
                </span>
                <span>
                  {t("reports.rejected")} <strong className="text-ink">{data.approvals.rejected}</strong>
                </span>
                <span>
                  {t("reports.waiting")} <strong className="text-ink">{data.approvals.pending}</strong>
                </span>
              </p>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}

export function ReportsPage() {
  const { t } = useTranslation();
  const [preset, setPreset] = useState<(typeof PRESETS)[number] | "custom">(30);
  const [range, setRange] = useState(() => daysBack(30));
  const invalid = !range.from || !range.to || range.from > range.to || spanDays(range.from, range.to) > MAX_DAYS;

  const query = useMemo(() => {
    const p = new URLSearchParams({ from: range.from, to: range.to, tz: BROWSER_TZ });
    return `?${p}`;
  }, [range]);
  const report = useOrgData(
    (org, signal) => (invalid ? Promise.resolve(null) : fleetApi.reports.summary(org, query, signal)),
    query,
  );
  const data = report.data;
  const dateInput =
    "h-9 rounded-full border border-line-2 bg-card px-3.5 text-[13.5px] tabular-nums transition focus:border-accent focus:outline-none focus:ring-4 focus:ring-accent/15";

  return (
    <FleetLayout>
      <PageHeader
        title={t("reports.title")}
        subtitle={t("reports.subtitle")}
        actions={
          <div className="flex gap-2">
            {(
              [
                ["pdf", fleetApi.reports.pdfUrl, "reports.downloadPdf", "reports.downloadPdfHint"],
                ["csv", fleetApi.reports.csvUrl, "reports.download", "reports.downloadHint"],
              ] as const
            ).map(([kind, url, label, hint]) => (
              <a
                key={kind}
                href={invalid ? undefined : url(report.orgId, query)}
                aria-disabled={invalid}
                download
                title={t(hint)}
                className={`inline-flex h-9 items-center rounded-full border border-line-2 bg-card px-4 text-[14px] font-medium transition hover:bg-hover ${
                  invalid ? "pointer-events-none opacity-55" : ""
                }`}
              >
                {t(label)}
              </a>
            ))}
          </div>
        }
      />
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div
          className="inline-flex gap-0.5 rounded-full bg-sand p-[3px]"
          role="radiogroup"
          aria-label={t("reports.period")}
        >
          {[...PRESETS, "custom" as const].map((p) => (
            <button
              key={p}
              type="button"
              role="radio"
              aria-checked={preset === p}
              onClick={() => {
                setPreset(p);
                if (p !== "custom") setRange(daysBack(p));
              }}
              className={`whitespace-nowrap rounded-full px-3.5 py-1.5 text-[13px] font-medium transition ${
                preset === p ? "bg-card text-ink shadow-sm" : "text-ink-2 hover:text-ink"
              }`}
            >
              {p === "custom" ? t("reports.custom") : t(`reports.last${p}`)}
            </button>
          ))}
        </div>
        {preset === "custom" && (
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-[13px] text-ink-2">
              {t("reports.from")}
              <input
                type="date"
                value={range.from}
                max={range.to}
                onChange={(e) => setRange((r) => ({ ...r, from: e.target.value }))}
                className={dateInput}
              />
            </label>
            <label className="flex items-center gap-2 text-[13px] text-ink-2">
              {t("reports.to")}
              <input
                type="date"
                value={range.to}
                min={range.from}
                max={isoDay(new Date(Date.now() + 365 * 86_400_000))}
                onChange={(e) => setRange((r) => ({ ...r, to: e.target.value }))}
                className={dateInput}
              />
            </label>
          </div>
        )}
      </div>
      {!invalid && (
        <p className="-mt-2 mb-4 text-[12.5px] text-muted">
          {t("reports.range", { from: day(`${range.from}T12:00:00`), to: day(`${range.to}T12:00:00`) })}
        </p>
      )}
      {invalid && (
        <div className="mb-4">
          <Notice tone="error">{t("reports.invalid")}</Notice>
        </div>
      )}
      {report.error && (
        <div className="mb-4">
          <Notice tone="error">{report.error}</Notice>
        </div>
      )}
      {!invalid && !data && !report.error && <SkeletonRows rows={4} />}
      {data && data.trips === 0 && <EmptyState title={t("reports.empty")} />}
      {data && data.trips > 0 && <Summary data={data} />}
    </FleetLayout>
  );
}
