import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertRow } from "../../components/Alerts";
import { Button, EmptyState, Notice, PageHeader, SkeletonRows } from "../../components/kit";
import { ALERTS_CHANGED, announceAlertsChanged, useOpenAlert } from "../../lib/alerts";
import { type AlertNotification, fleetApi } from "../../lib/fleet";
import { dayLabel } from "../../lib/format";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

const PAGE_SIZE = 30;

/** Alerts grouped by the day they arrived, newest first. */
function byDay(items: AlertNotification[]): Array<[string, AlertNotification[]]> {
  const groups = new Map<string, AlertNotification[]>();
  for (const item of items) {
    const key = dayLabel(item.created_at);
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  return [...groups];
}

export function AlertsPage() {
  const { t } = useTranslation();
  const [unread, setUnread] = useState(false);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const open = useOpenAlert();
  const query = `?page=${page}&page_size=${PAGE_SIZE}${unread ? "&unread=1" : ""}`;
  const alerts = useOrgData((org, signal) => fleetApi.alerts.page(org, query, signal), query);
  const { reload, orgId } = alerts;

  // Read elsewhere (the bell, another tab's poll) → show it here too.
  useEffect(() => {
    window.addEventListener(ALERTS_CHANGED, reload);
    return () => window.removeEventListener(ALERTS_CHANGED, reload);
  }, [reload]);

  const data = alerts.data;
  const pages = data ? Math.max(1, Math.ceil(data.count / PAGE_SIZE)) : 1;
  const hasUnread = data?.results.some((n) => n.read_at === null);

  const readAll = async () => {
    setError(null);
    try {
      await fleetApi.alerts.readAll(orgId);
      announceAlertsChanged();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <FleetLayout>
      <PageHeader
        title={t("alerts.title")}
        subtitle={t("alerts.subtitle")}
        actions={
          hasUnread && (
            <Button size="sm" onClick={readAll}>
              {t("alerts.readAll")}
            </Button>
          )
        }
      />
      <div
        className="mb-4 inline-flex gap-0.5 rounded-full bg-sand p-[3px]"
        role="radiogroup"
        aria-label={t("alerts.show")}
      >
        {[false, true].map((u) => (
          <button
            key={String(u)}
            type="button"
            role="radio"
            aria-checked={unread === u}
            onClick={() => {
              setUnread(u);
              setPage(1);
            }}
            className={`rounded-full px-3.5 py-1.5 text-[13px] font-medium transition ${
              unread === u ? "bg-card text-ink shadow-sm" : "text-ink-2 hover:text-ink"
            }`}
          >
            {u ? t("alerts.unreadOnly") : t("common.all")}
          </button>
        ))}
      </div>

      {(alerts.error || error) && (
        <div className="mb-4">
          <Notice tone="error">{alerts.error ?? error}</Notice>
        </div>
      )}
      {!data && !alerts.error && <SkeletonRows rows={4} />}
      {data && data.count === 0 && (
        <EmptyState
          title={unread ? t("alerts.noneUnread") : t("alerts.emptyTitle")}
          body={unread ? undefined : t("alerts.emptyBody")}
        />
      )}
      {data && data.count > 0 && (
        <div className="flex flex-col gap-6">
          {byDay(data.results).map(([label, items]) => (
            <section key={label}>
              <h2 className="mb-2 px-1 text-[13px] font-medium text-muted">{label}</h2>
              <ul className="overflow-hidden rounded-2xl border border-line bg-card shadow-card [&>li+li]:border-t [&>li+li]:border-line">
                {items.map((item) => (
                  <li key={item.id}>
                    <AlertRow item={item} onOpen={(i) => void open(i)} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {pages > 1 && (
            <nav className="flex items-center justify-between text-[13px] text-ink-2" aria-label={t("common.pages")}>
              <span>{t("common.pageOf", { page, pages, count: data.count })}</span>
              <div className="flex gap-2">
                <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  {t("common.previous")}
                </Button>
                <Button size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                  {t("common.next")}
                </Button>
              </div>
            </nav>
          )}
        </div>
      )}
    </FleetLayout>
  );
}
