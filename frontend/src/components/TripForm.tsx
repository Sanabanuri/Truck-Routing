import { useState } from "react";
import { nextHour, toLocalInput } from "../lib/format";
import type { Place, PlanRequest } from "../types";
import { PlaceInput } from "./PlaceInput";
import { Spinner, Toggle, inputCls, labelCls } from "./ui";

const INTERVALS = [10, 25, 50] as const;
const LOAD_PRESETS = [
  { lb: 25_000, note: "Light" },
  { lb: 38_000, note: "Mid" },
  { lb: 45_000, note: "Heavy" },
];

const EXAMPLES: Array<{ label: string; origin: Place; destination: Place }> = [
  {
    label: "Denver → Salt Lake City",
    origin: { name: "Denver", region: "Colorado, US", lat: 39.7392, lon: -104.9903 },
    destination: { name: "Salt Lake City", region: "Utah, US", lat: 40.7608, lon: -111.891 },
  },
  {
    label: "Chicago → Memphis",
    origin: { name: "Chicago", region: "Illinois, US", lat: 41.8781, lon: -87.6298 },
    destination: { name: "Memphis", region: "Tennessee, US", lat: 35.1495, lon: -90.049 },
  },
  {
    label: "Dallas → Denver",
    origin: { name: "Dallas", region: "Texas, US", lat: 32.7767, lon: -96.797 },
    destination: { name: "Denver", region: "Colorado, US", lat: 39.7392, lon: -104.9903 },
  },
];

const errorCls = "-mt-1 text-[12.5px] text-danger";

interface Props {
  initial?: PlanRequest | null;
  busy: boolean;
  onSubmit: (req: PlanRequest) => void;
}

function toPlace(p: PlanRequest["origin"]): Place {
  const [name, ...region] = p.label.split(",");
  return { name: name.trim(), region: region.join(",").trim(), lat: p.lat, lon: p.lon };
}

export function TripForm({ initial, busy, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(initial ? toPlace(initial.origin) : null);
  const [destination, setDestination] = useState<Place | null>(initial ? toPlace(initial.destination) : null);
  const [departure, setDeparture] = useState(() => toLocalInput(initial ? new Date(initial.departure) : nextHour()));
  const [load, setLoad] = useState(initial ? String(initial.load_lb) : "38000");
  const [intervalMi, setIntervalMi] = useState<(typeof INTERVALS)[number]>(initial?.interval_mi ?? 25);
  const [hos, setHos] = useState(initial?.hos ?? true);
  const [touched, setTouched] = useState(false);

  const loadNum = Number(load.replace(/,/g, ""));
  const loadValid = load.trim() !== "" && Number.isFinite(loadNum) && loadNum >= 0 && loadNum <= 200_000;
  const departDate = new Date(departure);
  const now = Date.now();
  const departValid =
    !Number.isNaN(departDate.getTime()) &&
    departDate.getTime() > now - 60 * 60 * 1000 &&
    departDate.getTime() < now + 5 * 24 * 60 * 60 * 1000;
  const ready = origin && destination && loadValid && departValid;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!ready || busy) return;
    onSubmit({
      origin: { lat: origin.lat, lon: origin.lon, label: [origin.name, origin.region].filter(Boolean).join(", ") },
      destination: {
        lat: destination.lat,
        lon: destination.lon,
        label: [destination.name, destination.region].filter(Boolean).join(", "),
      },
      departure: departDate.toISOString(),
      load_lb: loadNum,
      interval_mi: intervalMi,
      hos,
    });
  };

  return (
    <form className="flex flex-col gap-3" onSubmit={submit} noValidate>
      <div className="relative flex flex-col gap-2">
        <PlaceInput label="From" marker="origin" value={origin} onChange={setOrigin} placeholder="City or address" />
        <button
          type="button"
          title="Swap origin and destination"
          aria-label="Swap origin and destination"
          className="absolute right-2 top-[52px] z-10 grid size-7 place-items-center rounded-full border border-line-2 bg-panel text-sm text-ink-2 transition hover:rotate-180 hover:bg-amber-soft"
          onClick={() => {
            setOrigin(destination);
            setDestination(origin);
          }}
        >
          ⇅
        </button>
        <PlaceInput label="To" marker="destination" value={destination} onChange={setDestination} placeholder="City or address" />
      </div>
      {touched && (!origin || !destination) && <p className={errorCls}>Pick both places from the suggestions.</p>}

      <div className="flex gap-2.5">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <label htmlFor="departure" className={labelCls}>
            Departure
          </label>
          <input
            id="departure"
            type="datetime-local"
            value={departure}
            min={toLocalInput(new Date())}
            onChange={(e) => setDeparture(e.target.value)}
            aria-invalid={touched && !departValid}
            className={inputCls}
          />
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <label htmlFor="load" className={labelCls}>
            Load weight
          </label>
          <div className="relative">
            <input
              id="load"
              inputMode="numeric"
              value={load}
              onChange={(e) => setLoad(e.target.value.replace(/[^\d,]/g, ""))}
              aria-invalid={touched && !loadValid}
              className={`${inputCls} pr-8 tabular-nums`}
            />
            <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[13px] text-muted">lb</span>
          </div>
        </div>
      </div>
      {touched && !departValid && <p className={errorCls}>Departure must be within the next 5 days.</p>}
      {touched && !loadValid && <p className={errorCls}>Enter a load between 0 and 200,000 lb.</p>}

      <div className="-mt-1 flex gap-1.5" role="group" aria-label="Load presets">
        {LOAD_PRESETS.map((p) => (
          <button
            key={p.lb}
            type="button"
            onClick={() => setLoad(String(p.lb))}
            className={`rounded-full border px-2.5 py-0.5 text-[12.5px] transition ${
              loadNum === p.lb ? "border-ink bg-ink text-on-ink" : "border-line-2 text-ink-2 hover:border-ink-2"
            }`}
          >
            {p.note} · {p.lb / 1000}k
          </button>
        ))}
      </div>

      <div className="flex items-end justify-between gap-2.5">
        <div className="flex flex-col gap-1.5">
          <span className={labelCls} id="interval-label">
            Weather check every
          </span>
          <div className="inline-flex gap-0.5 rounded-lg bg-sand p-[3px]" role="radiogroup" aria-labelledby="interval-label">
            {INTERVALS.map((v) => (
              <button
                key={v}
                type="button"
                role="radio"
                aria-checked={intervalMi === v}
                onClick={() => setIntervalMi(v)}
                className={`rounded-md px-3 py-1.5 font-medium transition ${
                  intervalMi === v ? "bg-card text-ink shadow-sm" : "text-ink-2 hover:text-ink"
                }`}
              >
                {v} mi
              </button>
            ))}
          </div>
        </div>
        <div className="pb-2">
          <Toggle checked={hos} onChange={setHos} title="30-min break after 8 h driving, 10-h rest after 11 h (FMCSA)">
            Rest stops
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
            <Spinner light /> Checking routes &amp; weather…
          </>
        ) : (
          "Find the safest route"
        )}
      </button>

      <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 text-[12.5px] text-muted">
        <span>Try</span>
        {EXAMPLES.map((ex) => (
          <button
            key={ex.label}
            type="button"
            className="font-medium text-sign underline decoration-sign/30 underline-offset-[3px] hover:decoration-current"
            onClick={() => {
              setOrigin(ex.origin);
              setDestination(ex.destination);
            }}
          >
            {ex.label}
          </button>
        ))}
      </div>
    </form>
  );
}
