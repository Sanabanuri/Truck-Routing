import { useTranslation } from "react-i18next";
import { RISK, RISK_KEYS, duration, tonnes } from "../lib/format";
import { useRegionProfiles } from "../lib/regions";
import { BAND_FACTORS, bandRanges, reading } from "../lib/risk";
import type { RegionCode, RegionProfile } from "../types";
import { Swatch } from "./ui";

const cell = "border-b border-line px-[3px] py-1.5 text-start align-top";

interface Props {
  /** The profile the current plan used; otherwise `fallback` is looked up. */
  profile?: RegionProfile | null;
  fallback?: RegionCode;
}

export function RiskRules({ profile, fallback = "pk" }: Props) {
  const { t } = useTranslation();
  const profiles = useRegionProfiles();
  const p = profile ?? profiles?.find((x) => x.code === fallback) ?? null;

  return (
    <details className="mt-5 border-t border-line pt-3">
      <summary className="cursor-pointer font-semibold text-ink-2">{t("rules.title")}</summary>
      {p && (
        <>
          <p className="mt-2 text-[12.5px] font-medium text-ink">{t("rules.profile", { name: t(`regions.${p.code}`) })}</p>
          <div className="-mx-1 overflow-x-auto px-1">
            <table className="mt-1.5 w-full min-w-[340px] border-collapse text-[11px] tabular-nums">
              <thead>
                <tr>
                  <th className={cell}>{t("rules.factor")}</th>
                  {RISK_KEYS.map((k) => (
                    <th key={k} className={`${cell} whitespace-nowrap font-semibold`}>
                      <Swatch color={RISK[k].color} className="me-1" />
                      {t(`risk.${k}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {BAND_FACTORS.map((f) => (
                  <tr key={f}>
                    <th className={`${cell} whitespace-nowrap font-semibold`}>{t(`factors.${f}`)}</th>
                    {bandRanges(f, p.factors[f]).map((c, i) => (
                      <td key={i} className={`${cell} whitespace-nowrap`}>
                        <bdi>{c}</bdi>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <ul className="mt-2.5 list-disc space-y-1 ps-[18px] text-[12.5px] text-ink-2">
        <li>{t("rules.worst")}</li>
        {p?.load_rules[0]?.max_gross_t != null && <li>{t("rules.light", { t: tonnes(p.load_rules[0].max_gross_t) })}</li>}
        {p && (
          <li>
            {t("rules.speed", {
              speed: reading("wind", p.truck_max_kmh),
              rest: t("form.restHint", {
                brk: duration(p.rest.break_h),
                after: duration(p.rest.break_after_h),
                rest: duration(p.rest.rest_h),
                shift: duration(p.rest.shift_driving_h),
              }),
            })}
          </li>
        )}
        <li>{t("rules.covers")}</li>
        <li>{t("rules.best")}</li>
        <li>{t("rules.edges")}</li>
        <li>{t("rules.missing")}</li>
      </ul>
    </details>
  );
}
