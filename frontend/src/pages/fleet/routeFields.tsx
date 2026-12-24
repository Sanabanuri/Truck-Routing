/** Route inputs shared by the trip and saved-route editors. */
import { useTranslation } from "react-i18next";
import { SelectField } from "../../components/kit";
import { PlaceInput } from "../../components/PlaceInput";
import { Toggle } from "../../components/ui";
import { num } from "../../lib/format";
import { REGION_CODES } from "../../lib/regions";
import type { IntervalKm, RegionCode } from "../../types";
import { INTERVALS, type RouteState } from "./route";

export function RouteFields({
  value,
  onChange,
  errors,
}: {
  value: RouteState;
  onChange: (v: RouteState) => void;
  errors?: Record<string, string>;
}) {
  const { t } = useTranslation();
  const set = <K extends keyof RouteState>(k: K, v: RouteState[K]) => onChange({ ...value, [k]: v });
  return (
    <>
      <div className="flex flex-col gap-2 sm:col-span-2">
        <PlaceInput
          label={t("form.from")}
          marker="origin"
          value={value.origin}
          onChange={(p) => set("origin", p)}
          placeholder={t("form.placePlaceholder")}
        />
        {errors?.origin && <p className="text-[12.5px] text-danger">{errors.origin}</p>}
        <PlaceInput
          label={t("form.to")}
          marker="destination"
          value={value.destination}
          onChange={(p) => set("destination", p)}
          placeholder={t("form.placePlaceholder")}
        />
        {errors?.destination && <p className="text-[12.5px] text-danger">{errors.destination}</p>}
      </div>
      <SelectField
        label={t("form.region")}
        value={value.region}
        onChange={(e) => set("region", e.target.value as RegionCode | "")}
      >
        <option value="">{t("form.regionAutoPending")}</option>
        {REGION_CODES.map((c) => (
          <option key={c} value={c}>
            {t(`regions.${c}`)}
          </option>
        ))}
      </SelectField>
      <SelectField
        label={t("form.interval")}
        value={value.interval_km}
        onChange={(e) => set("interval_km", Number(e.target.value) as IntervalKm)}
      >
        {INTERVALS.map((k) => (
          <option key={k} value={k}>
            {t("units.km", { n: num(k) })}
          </option>
        ))}
      </SelectField>
      <div className="sm:col-span-2">
        <Toggle checked={value.rest_stops} onChange={(v) => set("rest_stops", v)}>
          {t("form.restStops")}
        </Toggle>
      </div>
    </>
  );
}
