/**
 * A driver tells the fleet team about something on the road the forecast can't know.
 *
 * Built for a phone held in a parked cab: big targets, one choice, an optional
 * note, and the position taken from the phone if it will give one. Nothing here
 * blocks on the position: without it, the report still goes.
 */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ROAD_REPORT_KINDS, type RoadReportInput, type RoadReportKind, type Trip, fleetApi } from "../lib/fleet";
import { Notice } from "./kit";
import { Spinner } from "./ui";

const POSITION_WAIT_MS = 8000;
const NOTE_MAX = 300;

function position(): Promise<{ lat: number; lon: number } | null> {
  if (!("geolocation" in navigator)) return Promise.resolve(null);
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: +p.coords.latitude.toFixed(5), lon: +p.coords.longitude.toFixed(5) }),
      () => resolve(null),
      { enableHighAccuracy: false, timeout: POSITION_WAIT_MS, maximumAge: 60_000 },
    );
  });
}

export function RoadReportPanel({ orgId, trip }: { orgId: string; trip: Trip }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<RoadReportKind | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<"with" | "without" | null>(null);
  const first = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open) first.current?.focus();
  }, [open]);
  useEffect(() => {
    if (!sent) return;
    const id = window.setTimeout(() => setSent(null), 8000);
    return () => window.clearTimeout(id);
  }, [sent]);

  const close = () => {
    setOpen(false);
    setKind(null);
    setNote("");
    setError(null);
  };

  const send = async () => {
    if (!kind) return;
    setBusy(true);
    setError(null);
    try {
      const where = await position();
      const body: RoadReportInput = { kind, note: note.trim(), ...(where ?? {}) };
      await fleetApi.trips.report(orgId, trip.id, body);
      close();
      setSent(where ? "with" : "without");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <>
        {sent && (
          <Notice tone="success">{sent === "with" ? t("roadReport.sent") : t("roadReport.sentNoPosition")}</Notice>
        )}
        <button
          type="button"
          onClick={() => {
            setSent(null);
            setOpen(true);
          }}
          className="flex h-12 items-center justify-center rounded-full border border-line-2 text-[15px] font-medium text-ink transition hover:bg-hover"
        >
          {t("roadReport.open")}
        </button>
      </>
    );
  }

  return (
    <section aria-labelledby={`report-${trip.id}`} className="rounded-2xl border border-line bg-paper p-4">
      <h3 id={`report-${trip.id}`} className="text-[15px] font-semibold">
        {t("roadReport.title")}
      </h3>
      <p className="mt-0.5 text-[13px] text-muted">{t("roadReport.body")}</p>
      <div role="radiogroup" aria-labelledby={`report-${trip.id}`} className="mt-3 grid grid-cols-2 gap-2">
        {ROAD_REPORT_KINDS.map((k, i) => (
          <button
            key={k}
            ref={i === 0 ? first : undefined}
            type="button"
            role="radio"
            aria-checked={kind === k}
            onClick={() => setKind(k)}
            className={`min-h-12 rounded-xl border px-3 py-2 text-start text-[15px] font-medium transition ${
              kind === k ? "border-accent bg-accent-soft text-ink" : "border-line-2 bg-card text-ink hover:bg-hover"
            } ${k === "other" ? "col-span-2" : ""}`}
          >
            {t(`roadReport.kind.${k}`)}
          </button>
        ))}
      </div>
      <label className="mt-3 block">
        <span className="text-[13px] font-medium text-ink-2">{t("roadReport.note")}</span>
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value.slice(0, NOTE_MAX))}
          rows={2}
          maxLength={NOTE_MAX}
          placeholder={t("roadReport.notePlaceholder")}
          className="mt-1 block w-full resize-none rounded-xl border border-line-2 bg-card px-3 py-2.5 text-[15px] outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/20"
        />
      </label>
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      <div className="mt-3 grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={close}
          className="flex h-12 items-center justify-center rounded-full border border-line-2 text-[15px] font-medium text-ink transition hover:bg-hover"
        >
          {t("common.cancel")}
        </button>
        <button
          type="button"
          disabled={!kind || busy}
          onClick={send}
          className="flex h-12 items-center justify-center gap-2 rounded-full bg-accent text-[15px] font-semibold text-white transition hover:bg-accent-hover disabled:opacity-50"
        >
          {busy && <Spinner light />}
          {t("roadReport.send")}
        </button>
      </div>
      <p className="mt-2 text-[12px] text-muted">{t("roadReport.privacy")}</p>
    </section>
  );
}
