/** The header bell, and the alert row it shares with the alerts page. */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { alertTitle, announceAlertsChanged, levelKey, useOpenAlert, useUnreadAlerts, watchText } from "../lib/alerts";
import { type AlertNotification, fleetApi } from "../lib/fleet";
import { RISK, ago, shortPlace } from "../lib/format";
import { Link } from "../lib/Link";
import { useSession } from "../lib/useSession";
import { Lane, Spinner } from "./ui";

export function AlertRow({
  item,
  onOpen,
  compact = false,
}: {
  item: AlertNotification;
  onOpen: (item: AlertNotification) => void;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const a = item.alert;
  const unread = item.read_at === null;
  const detail = watchText(a.watch, t);
  return (
    <button
      type="button"
      onClick={() => onOpen(item)}
      className={`group flex w-full items-start gap-3 text-start transition hover:bg-hover ${
        compact ? "rounded-xl px-3 py-2.5" : "px-5 py-4"
      }`}
    >
      <span
        aria-hidden
        className="mt-[5px] size-2.5 shrink-0 rounded-full"
        style={{ background: RISK[levelKey(a.level_to)].color }}
      />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-3">
          <span className={`truncate text-[14px] ${unread ? "font-semibold text-ink" : "font-medium text-ink-2"}`}>
            {alertTitle(a, t)}
          </span>
          <time dateTime={item.created_at} className="shrink-0 text-[12px] text-muted">
            {ago(item.created_at)}
          </time>
        </span>
        <span className="mt-0.5 block truncate text-[13px] text-ink-2">
          <Lane from={shortPlace(a.trip.origin)} to={shortPlace(a.trip.destination)} />
          {a.trip.reference && (
            <>
              {" · "}
              <bdi>{a.trip.reference}</bdi>
            </>
          )}
        </span>
        {detail && <span className="mt-0.5 block truncate text-[12.5px] text-muted">{detail}</span>}
      </span>
      {unread && <span className="sr-only">{t("alerts.unread")}</span>}
      {unread && <span aria-hidden className="mt-[7px] size-1.5 shrink-0 rounded-full bg-accent" />}
    </button>
  );
}

const BELL = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
    <path d="M6 9.5a6 6 0 0 1 12 0c0 4.6 1.6 6.4 2.4 7.1H3.6C4.4 15.9 6 14.1 6 9.5z" strokeLinejoin="round" />
    <path d="M10 19.6a2.2 2.2 0 0 0 4 0" strokeLinecap="round" />
  </svg>
);

export function AlertsBell() {
  const { t } = useTranslation();
  const { active } = useSession();
  const { count } = useUnreadAlerts();
  const open = useOpenAlert();
  const [shown, setShown] = useState(false);
  const [items, setItems] = useState<AlertNotification[] | null>(null);
  const [error, setError] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const orgId = active?.organization.id;

  useEffect(() => {
    if (!shown || !orgId) return;
    const ctrl = new AbortController();
    setError(false);
    fleetApi.alerts.page(orgId, "?page_size=6", ctrl.signal).then(
      (p) => setItems(p.results),
      (e: Error) => e.name !== "AbortError" && setError(true),
    );
    const onDown = (e: PointerEvent) => !root.current?.contains(e.target as Node) && setShown(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setShown(false);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      ctrl.abort();
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [shown, orgId]);

  if (!orgId) return null;

  const readAll = async () => {
    await fleetApi.alerts.readAll(orgId);
    setItems((list) => list?.map((n) => ({ ...n, read_at: n.read_at ?? new Date().toISOString() })) ?? null);
    announceAlertsChanged();
  };

  const label = count ? t("alerts.bellUnread", { count }) : t("alerts.bell");
  return (
    <div ref={root} className="relative">
      <button
        type="button"
        aria-label={label}
        title={label}
        aria-haspopup="dialog"
        aria-expanded={shown}
        onClick={() => setShown((s) => !s)}
        className="relative grid size-9 place-items-center rounded-full text-ink-2 transition hover:bg-hover hover:text-ink"
      >
        {BELL}
        {count > 0 && (
          <span className="absolute -end-0.5 -top-0.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-danger px-1 text-[10.5px] font-semibold tabular-nums text-white ring-2 ring-panel">
            {count > 99 ? "99+" : count}
          </span>
        )}
      </button>
      {shown && (
        <div
          role="dialog"
          aria-label={t("alerts.title")}
          className="absolute end-0 top-11 z-30 w-[min(380px,calc(100vw-2rem))] animate-rise rounded-2xl border border-line bg-panel p-1.5 shadow-float"
        >
          <div className="flex items-center justify-between px-3 pb-1.5 pt-2">
            <h2 className="font-display text-[15px] font-semibold">{t("alerts.title")}</h2>
            {count > 0 && (
              <button type="button" onClick={readAll} className="text-[13px] font-medium text-accent hover:underline">
                {t("alerts.readAll")}
              </button>
            )}
          </div>
          <div className="max-h-[60dvh] overflow-y-auto">
            {error && <p className="px-3 py-6 text-center text-[13px] text-muted">{t("errors.generic")}</p>}
            {!error && items === null && (
              <div className="grid place-items-center py-8">
                <Spinner />
              </div>
            )}
            {items?.length === 0 && (
              <div className="px-6 py-8 text-center">
                <p className="text-[14px] font-medium">{t("alerts.emptyTitle")}</p>
                <p className="mt-1 text-[13px] text-muted">{t("alerts.emptyBody")}</p>
              </div>
            )}
            {items?.map((item) => (
              <AlertRow
                key={item.id}
                item={item}
                compact
                onOpen={(i) => {
                  setShown(false);
                  void open(i);
                }}
              />
            ))}
          </div>
          <div className="mt-1 border-t border-line px-1.5 pt-1.5">
            <Link
              to="/fleet/alerts"
              onClick={() => setShown(false)}
              className="block rounded-xl px-3 py-2 text-center text-[13.5px] font-medium text-accent hover:bg-hover"
            >
              {t("alerts.seeAll")}
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
