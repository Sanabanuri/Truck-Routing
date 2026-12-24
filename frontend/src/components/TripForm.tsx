import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { duration, nextHour, num, toLocalInput, tonnes, tzName } from "../lib/format";
import { api } from "../lib/api";
import { REGION_CODES, useRegionProfiles } from "../lib/regions";
import { DEFAULT_VEHICLE } from "../lib/share";
import type { FleetVehicle } from "../lib/fleet";
import type { IntervalKm, Place, PlanRequest, RegionCode } from "../types";
import { PlaceInput } from "./PlaceInput";
import { Spinner, Toggle, inputCls, labelCls } from "./ui";

const INTERVALS: IntervalKm[] = [10, 25, 50];
const MAX_DAYS_AHEAD = 5;

/** Typical trucks on Pakistani and GCC roads. */
const PRESETS = [
  { id: "light", weight: 7.5, height: 3.2, axles: 2 },
  { id: "rigid", weight: 25, height: 3.8, axles: 3 },
  { id: "trailer", weight: 40, height: 4.2, axles: 5 },
  { id: "heavy", weight: 60, height: 4.5, axles: 6 },
] as const;

const EXAMPLES: Array<{ origin: Place; destination: Place }> = [
  {
    origin: { name: "Karachi", region: "Sindh, PK", lat: 24.8607, lon: 67.0011 },
    destination: { name: "Lahore", region: "Punjab, PK", lat: 31.5204, lon: 74.3587 },
  },
  {
    origin: { name: "Lahore", region: "Punjab, PK", lat: 31.5204, lon: 74.3587 },
    destination: { name: "Islamabad", region: "PK", lat: 33.6844, lon: 73.0479 },
  },
  {
    origin: { name: "Dubai", region: "AE", lat: 25.2048, lon: 55.2708 },
    destination: { name: "Riyadh", region: "SA", lat: 24.7136, lon: 46.6753 },
  },
];

const errorCls = "-mt-1 text-[12.5px] text-danger";
const unitCls = "pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-[13px] text-muted";

interface Props {
  initial?: PlanRequest | null;
  busy: boolean;
  /** The signed-in organization's active vehicles, when there are any. */
  fleet?: FleetVehicle[] | null;
  /** The fleet vehicle the trip was last planned with. */
  initialVehicleId?: string | null;
  /** `vehicleId` is set only while the dimensions still match that fleet vehicle. */
  onSubmit: (req: PlanRequest, vehicleId: string | null) => void;
}

function toPlace(p: PlanRequest["origin"]): Place {
  const [name, ...region] = p.label.split(",");
  return { name: name.trim(), region: region.join(",").trim(), lat: p.lat, lon: p.lon };
}

const label = (p: Place) => [p.name, p.region].filter(Boolean).join(", ");

/** Parse a decimal typed with either separator; NaN when empty or invalid. */
function decimal(v: string): number {
  const s = v.trim().replace(",", ".");
  return s === "" ? Number.NaN : Number(s);
}

function inRange(n: number, min: number, max: number) {
  return Number.isFinite(n) && n >= min && n <= max;
}

/** Whether the form's vehicle fields still describe this fleet vehicle. */
function sameVehicle(v: FleetVehicle, weight: number, height: number, axles: number, hazmat: boolean) {
  return (
    v.gross_weight_t === weight &&
    (v.height_m ?? Number.NaN).toString() === height.toString() &&
    (v.axle_count ?? Number.NaN).toString() === axles.toString() &&
    v.hazmat === hazmat
  );
}

export function TripForm({ initial, busy, fleet, initialVehicleId = null, onSubmit }: Props) {
  const { t } = useTranslation();
  const ids = useId();
  const profiles = useRegionProfiles();
  const [origin, setOrigin] = useState<Place | null>(initial ? toPlace(initial.origin) : null);
  const [destination, setDestination] = useState<Place | null>(initial ? toPlace(initial.destination) : null);
  const [departure, setDeparture] = useState(() => toLocalInput(initial ? new Date(initial.departure) : nextHour()));
  const v = initial?.vehicle ?? DEFAULT_VEHICLE;
  const [weight, setWeight] = useState(String(v.gross_weight_t));
  const [height, setHeight] = useState(v.height_m != null ? String(v.height_m) : "");
  const [axles, setAxles] = useState(v.axle_count != null ? String(v.axle_count) : "");
  const [hazmat, setHazmat] = useState(v.hazmat);
  const [intervalKm, setIntervalKm] = useState<IntervalKm>(initial?.interval_km ?? 25);
  const [restStops, setRestStops] = useState(initial?.rest_stops ?? true);
  const [region, setRegion] = useState<RegionCode | "auto">(initial?.region ?? "auto");
  const [detected, setDetected] = useState<RegionCode | null>(null);
  const [touched, setTouched] = useState(false);
  const [fleetId, setFleetId] = useState<string | null>(initialVehicleId);

  // Show which profile "automatic" resolves to for the chosen origin.
  useEffect(() => {
    if (!origin) {
      setDetected(null);
      return;
    }
    const ctrl = new AbortController();
    api.detectRegion(origin.lat, origin.lon, ctrl.signal).then(setDetected, () => undefined);
    return () => ctrl.abort();
  }, [origin]);

  const weightNum = decimal(weight);
  const heightNum = decimal(height);
  const axlesNum = decimal(axles);
  const weightValid = inRange(weightNum, 1, 100);
  const heightValid = height.trim() === "" || inRange(heightNum, 1.5, 5.5);
  const axlesValid = axles.trim() === "" || (inRange(axlesNum, 2, 12) && Number.isInteger(axlesNum));
  const departDate = new Date(departure);
  const now = Date.now();
  const departValid =
    !Number.isNaN(departDate.getTime()) &&
    departDate.getTime() > now - 60 * 60 * 1000 &&
    departDate.getTime() < now + MAX_DAYS_AHEAD * 24 * 60 * 60 * 1000;
  const ready = origin && destination && weightValid && heightValid && axlesValid && departValid;

  const effective = region === "auto" ? detected : region;
  const policy = profiles?.find((p) => p.code === effective)?.rest;
  const activePreset = PRESETS.find((p) => p.weight === weightNum && p.height === heightNum && p.axles === axlesNum);
  const fleetVehicle = fleet?.find((v) => v.id === fleetId && sameVehicle(v, weightNum, heightNum, axlesNum, hazmat)) ?? null;

  const applyFleetVehicle = (id: string) => {
    const v = fleet?.find((f) => f.id === id);
    setFleetId(v?.id ?? null);
    if (!v) return;
    setWeight(String(v.gross_weight_t));
    setHeight(v.height_m != null ? String(v.height_m) : "");
    setAxles(v.axle_count != null ? String(v.axle_count) : "");
    setHazmat(v.hazmat);
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!ready || busy) return;
    onSubmit({
      origin: { lat: origin.lat, lon: origin.lon, label: label(origin) },
      destination: { lat: destination.lat, lon: destination.lon, label: label(destination) },
      departure: departDate.toISOString(),
      vehicle: {
        gross_weight_t: weightNum,
        ...(height.trim() !== "" && { height_m: heightNum }),
        ...(axles.trim() !== "" && { axle_count: axlesNum }),
        hazmat,
      },
      interval_km: intervalKm,
      rest_stops: restStops,
      ...(region !== "auto" && { region }),
    }, fleetVehicle?.id ?? null);
  };

  const numberInput = (
    id: string,
    value: string,
    set: (s: string) => void,
    unit: string,
    invalid: boolean,
    mode: "decimal" | "numeric" = "decimal",
  ) => (
    <div className="relative">
      <input
        id={id}
        inputMode={mode}
        value={value}
        onChange={(e) => set(e.target.value.replace(mode === "numeric" ? /[^\d]/g : /[^\d.,]/g, "").slice(0, 6))}
        aria-invalid={touched && invalid}
        dir="ltr"
        className={`${inputCls} tabular-nums ${unit ? "pe-8" : ""}`}
      />
      {unit && <span className={unitCls}>{unit}</span>}
    </div>
  );

  return (
    <form className="flex flex-col gap-3" onSubmit={submit} noValidate>
      <div className="relative flex flex-col gap-2">
        <PlaceInput label={t("form.from")} marker="origin" value={origin} onChange={setOrigin} placeholder={t("form.placePlaceholder")} />
        <button
          type="button"
          title={t("form.swap")}
          aria-label={t("form.swap")}
          className="absolute end-2 top-[52px] z-10 grid size-7 place-items-center rounded-full border border-line-2 bg-panel text-sm text-ink-2 transition hover:rotate-180 hover:bg-amber-soft"
          onClick={() => {
            setOrigin(destination);
            setDestination(origin);
          }}
        >
          ⇅
        </button>
        <PlaceInput label={t("form.to")} marker="destination" value={destination} onChange={setDestination} placeholder={t("form.placePlaceholder")} />
      </div>
      {touched && (!origin || !destination) && <p className={errorCls}>{t("form.pickBoth")}</p>}

      <div className="grid grid-cols-[1.15fr_1fr] gap-2.5">
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor={`${ids}-departure`} className={labelCls}>
            {t("form.departure")}
          </label>
          <input
            id={`${ids}-departure`}
            type="datetime-local"
            value={departure}
            min={toLocalInput(new Date())}
            onChange={(e) => setDeparture(e.target.value)}
            aria-invalid={touched && !departValid}
            aria-describedby={`${ids}-tz`}
            className={inputCls}
          />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor={`${ids}-region`} className={labelCls}>
            {t("form.region")}
          </label>
          <select
            id={`${ids}-region`}
            value={region}
            onChange={(e) => setRegion(e.target.value as RegionCode | "auto")}
            className={`${inputCls} cursor-pointer pe-2`}
          >
            <option value="auto">
              {detected ? t("form.regionAuto", { name: t(`regions.${detected}`) }) : t("form.regionAutoPending")}
            </option>
            {REGION_CODES.map((code) => (
              <option key={code} value={code}>
                {t(`regions.${code}`)}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p id={`${ids}-tz`} className="-mt-1.5 text-[11.5px] text-muted">
        {t("form.departureHint", { tz: tzName() })}
      </p>
      {touched && !departValid && <p className={errorCls}>{t("form.departureError")}</p>}

      <fieldset className="flex flex-col gap-2 rounded-[10px] border border-line bg-card/60 p-2.5">
        <legend className={`${labelCls} px-1`}>{t("form.vehicle")}</legend>
        {fleet && fleet.length > 0 && (
          <select
            aria-label={t("form.fleetVehicle")}
            value={fleetVehicle?.id ?? ""}
            onChange={(e) => applyFleetVehicle(e.target.value)}
            className={`${inputCls} cursor-pointer pe-2`}
          >
            <option value="">{t("form.fleetVehicleNone")}</option>
            {fleet.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} · {v.registration} · {tonnes(v.gross_weight_t)}
              </option>
            ))}
          </select>
        )}
        <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("presets.label")}>
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={activePreset?.id === p.id}
              onClick={() => {
                setWeight(String(p.weight));
                setHeight(String(p.height));
                setAxles(String(p.axles));
              }}
              className={`rounded-full border px-2.5 py-0.5 text-[12.5px] transition ${
                activePreset?.id === p.id ? "border-ink bg-ink text-on-ink" : "border-line-2 text-ink-2 hover:border-ink-2"
              }`}
            >
              {t(`presets.${p.id}`)} · {tonnes(p.weight)}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-[1.2fr_1fr_0.8fr] gap-2">
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor={`${ids}-weight`} className="text-[11.5px] font-medium text-ink-2">
              {t("form.weight")}
            </label>
            {numberInput(`${ids}-weight`, weight, setWeight, "t", !weightValid)}
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor={`${ids}-height`} className="text-[11.5px] font-medium text-ink-2">
              {t("form.height")}
            </label>
            {numberInput(`${ids}-height`, height, setHeight, "m", !heightValid)}
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor={`${ids}-axles`} className="text-[11.5px] font-medium text-ink-2">
              {t("form.axles")}
            </label>
            {numberInput(`${ids}-axles`, axles, setAxles, "", !axlesValid, "numeric")}
          </div>
        </div>
        {touched && !weightValid && <p className={errorCls}>{t("form.weightError")}</p>}
        {touched && !heightValid && <p className={errorCls}>{t("form.heightError")}</p>}
        {touched && !axlesValid && <p className={errorCls}>{t("form.axlesError")}</p>}
        <Toggle checked={hazmat} onChange={setHazmat} title={t("form.hazmatHint")}>
          {t("form.hazmat")}
        </Toggle>
      </fieldset>

      <div className="flex items-end justify-between gap-2.5">
        <div className="flex flex-col gap-1.5">
          <span className={labelCls} id={`${ids}-interval`}>
            {t("form.interval")}
          </span>
          <div className="inline-flex gap-0.5 rounded-lg bg-sand p-[3px]" role="radiogroup" aria-labelledby={`${ids}-interval`}>
            {INTERVALS.map((k) => (
              <button
                key={k}
                type="button"
                role="radio"
                aria-checked={intervalKm === k}
                onClick={() => setIntervalKm(k)}
                className={`rounded-md px-3 py-1.5 font-medium transition ${
                  intervalKm === k ? "bg-card text-ink shadow-sm" : "text-ink-2 hover:text-ink"
                }`}
              >
                {t("units.km", { n: num(k) })}
              </button>
            ))}
          </div>
        </div>
        <div className="pb-2">
          <Toggle
            checked={restStops}
            onChange={setRestStops}
            title={
              policy
                ? t("form.restHint", {
                    brk: duration(policy.break_h),
                    after: duration(policy.break_after_h),
                    rest: duration(policy.rest_h),
                    shift: duration(policy.shift_driving_h),
                  })
                : undefined
            }
          >
            {t("form.restStops")}
          </Toggle>
        </div>
      </div>

      <button
        type="submit"
        disabled={busy}
        className="mt-0.5 flex h-11 items-center justify-center gap-2.5 rounded-[9px] bg-ink font-display text-[17px] font-semibold tracking-wide text-on-ink transition hover:opacity-90 active:translate-y-px disabled:cursor-progress disabled:opacity-85"
      >
        {busy ? (
          <>
            <Spinner light /> {t("form.submitting")}
          </>
        ) : (
          t("form.submit")
        )}
      </button>

      <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 text-[12.5px] text-muted">
        <span>{t("form.try")}</span>
        {EXAMPLES.map((ex) => (
          <button
            key={`${ex.origin.name}-${ex.destination.name}`}
            type="button"
            className="font-medium text-sign underline decoration-sign/30 underline-offset-[3px] hover:decoration-current"
            onClick={() => {
              setOrigin(ex.origin);
              setDestination(ex.destination);
            }}
          >
            {ex.origin.name} <span className="inline-block rtl:-scale-x-100">→</span> {ex.destination.name}
          </button>
        ))}
      </div>
    </form>
  );
}
