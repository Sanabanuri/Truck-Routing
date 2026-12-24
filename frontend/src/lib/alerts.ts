/** Alert wording and the unread counter shared by the header bell and the alerts page. */
import { useCallback, useEffect, useState } from "react";
import type { TFunction } from "i18next";
import { type AlertNotification, type TripAlert, type TripWatch, fleetApi } from "./fleet";
import { RISK_KEYS, clock, km, list, weekday } from "./format";
import { navigate } from "./router";
import { useSession } from "./useSession";

/** Fired after alerts are read anywhere, so every counter on screen agrees. */
export const ALERTS_CHANGED = "lanecast:alerts-changed";
const POLL_MS = 60_000;

export function levelKey(level: number): (typeof RISK_KEYS)[number] {
  return RISK_KEYS[Math.max(0, Math.min(RISK_KEYS.length - 1, level))];
}

export function alertTitle(a: TripAlert, t: TFunction): string {
  const level = t(`risk.${levelKey(a.level_to)}`);
  return a.kind === "risk_rose" ? t("alerts.rose", { level }) : t("alerts.eased", { level });
}

/** "Fog, Heat · km 340 · Thu 4:00 AM": where and when the worst of it is. */
export function watchText(w: Partial<TripWatch> | null | undefined, t: TFunction): string {
  if (!w) return "";
  const parts: string[] = [];
  if (w.factors?.length) parts.push(list(w.factors.map((f) => t(`factors.${f}`))));
  if (w.km != null) parts.push(t("alerts.atKm", { km: km(w.km) }));
  if (w.eta) parts.push(`${weekday(w.eta, w.tz ?? undefined)} ${clock(w.eta, w.tz ?? undefined)}`);
  return parts.join(" · ");
}

export function announceAlertsChanged(): void {
  window.dispatchEvent(new Event(ALERTS_CHANGED));
}

/** Unread alerts in the active organization, refreshed every minute while the tab is visible. */
export function useUnreadAlerts(): { count: number; refresh: () => void } {
  const { active, user } = useSession();
  const orgId = user ? active?.organization.id : undefined;
  const [count, setCount] = useState(0);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    if (!orgId) {
      setCount(0);
      return;
    }
    let ctrl = new AbortController();
    const load = () => {
      if (document.visibilityState !== "visible") return;
      ctrl.abort();
      ctrl = new AbortController();
      fleetApi.alerts.unreadCount(orgId, ctrl.signal).then(
        (r) => setCount(r.count),
        () => {}, // a missed poll is retried on the next tick
      );
    };
    load();
    const timer = window.setInterval(load, POLL_MS);
    document.addEventListener("visibilitychange", load);
    window.addEventListener(ALERTS_CHANGED, load);
    return () => {
      ctrl.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
      window.removeEventListener(ALERTS_CHANGED, load);
    };
  }, [orgId, version]);

  return { count, refresh };
}

/** Opens an alert: marks it read and goes to its trip. */
export function useOpenAlert() {
  const { active } = useSession();
  return async (item: AlertNotification) => {
    const orgId = active?.organization.id;
    if (orgId && item.read_at === null) {
      try {
        await fleetApi.alerts.read(orgId, item.id);
      } finally {
        announceAlertsChanged();
      }
    }
    const a = item.alert.trip;
    navigate(`/fleet/trips?q=${encodeURIComponent(a.reference || a.origin)}`);
  };
}
