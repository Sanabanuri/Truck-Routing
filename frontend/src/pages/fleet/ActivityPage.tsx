import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, EmptyState, Notice, PageHeader, SkeletonRows } from "../../components/kit";
import { AUDIT_TYPES, type AuditEvent, type AuditType, fleetApi } from "../../lib/fleet";
import { clock, dateTime, dayLabel } from "../../lib/format";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

const PAGE_SIZE = 50;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}T/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-/i;

function byDay(items: AuditEvent[]): Array<[string, AuditEvent[]]> {
  const groups = new Map<string, AuditEvent[]>();
  for (const item of items) {
    const key = dayLabel(item.created_at);
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  return [...groups];
}

/** "Weight: 40 → 44" for plain values; just the field's name for ids, private details and long text. */
function ChangeList({ event }: { event: AuditEvent }) {
  const { t, i18n } = useTranslation();
  const entries = Object.entries(event.changes ?? {});
  if (entries.length === 0) return null;
  const show = (field: string, v: unknown): string | null => {
    if (v === null || v === "") return "—";
    if (field === "approval_from") return t(`org.approvalFromOption.${String(v)}`, { defaultValue: String(v) });
    if (typeof v === "boolean") return v ? t("common.yes") : t("common.no");
    if (typeof v === "number") return v.toLocaleString(i18n.language);
    if (typeof v !== "string" || UUID.test(v) || v.length > 80) return null;
    if (ISO_DATE.test(v)) return dateTime(v);
    if (field === "role") return t(`roles.${v}.name`);
    if (field === "status") return t(`trips.status.${v}`, { defaultValue: v });
    return v;
  };
  return (
    <ul className="mt-1 flex flex-col gap-0.5 text-[12.5px] text-ink-2">
      {entries.map(([field, [from, to]]) => {
        const label = t(`activity.fields.${field}`, { defaultValue: field });
        if (to === "changed") return <li key={field}>{t("activity.changedPrivate", { field: label })}</li>;
        if (field === "note") return <li key={field}>“{String(to)}”</li>;
        const a = show(field, from);
        const b = show(field, to);
        return (
          <li key={field}>
            {a !== null && b !== null && event.action.endsWith(".updated") ? (
              <>
                {label}: <bdi>{a}</bdi> <span className="inline-block text-muted [&:dir(rtl)]:-scale-x-100">→</span>{" "}
                <bdi className="text-ink">{b}</bdi>
              </>
            ) : (
              t("activity.changedField", { field: label })
            )}
          </li>
        );
      })}
    </ul>
  );
}

const WHO = "\u0001";
const TARGET = "\u0002";

/**
 * "Sana added vehicle LES-1234" in the reader's language, word order and all, with the
 * person and the thing set apart. Names go in as React text, never as markup.
 */
function Sentence({ event, who }: { event: AuditEvent; who: string }) {
  const { t, i18n } = useTranslation();
  const key = `activity.action.${event.action}`;
  const vars = { who: WHO, target: TARGET };
  const text = i18n.exists(key) ? t(key, vars) : t("activity.unknown", { ...vars, action: event.action });
  return (
    <>
      {text
        .split(WHO)
        .flatMap((chunk, i) => (i === 0 ? [chunk] : [WHO, chunk]))
        .flatMap((chunk) =>
          chunk === WHO ? [chunk] : chunk.split(TARGET).flatMap((c, i) => (i === 0 ? [c] : [TARGET, c])),
        )
        .map((part, i) =>
          part === WHO ? (
            <span key={i} className="font-medium">
              {who}
            </span>
          ) : part === TARGET ? (
            <bdi key={i} className="font-medium">
              {event.target_label || "—"}
            </bdi>
          ) : (
            part
          ),
        )}
    </>
  );
}

function EventRow({ event }: { event: AuditEvent }) {
  const { t } = useTranslation();
  const who = event.actor ? event.actor.name || event.actor.email : t("activity.system");
  return (
    <div className="flex gap-3 px-4 py-3">
      <time
        dateTime={event.created_at}
        title={dateTime(event.created_at)}
        className="w-16 shrink-0 pt-px text-[12.5px] tabular-nums text-muted"
      >
        {clock(event.created_at)}
      </time>
      <div className="min-w-0 flex-1">
        <p className="text-[14px] leading-snug">
          <Sentence event={event} who={who} />
        </p>
        <ChangeList event={event} />
      </div>
      {event.actor?.email && event.actor.name && (
        <span
          className="hidden max-w-[220px] shrink-0 truncate pt-px text-[12px] text-muted md:block"
          title={event.ip ?? ""}
        >
          <bdi dir="ltr">{event.actor.email}</bdi>
        </span>
      )}
    </div>
  );
}

export function ActivityPage() {
  const { t } = useTranslation();
  const [type, setType] = useState<AuditType | "">("");
  const [page, setPage] = useState(1);
  const query = `?page=${page}&page_size=${PAGE_SIZE}${type ? `&type=${type}` : ""}`;
  const events = useOrgData((org, signal) => fleetApi.activity(org, query, signal), query);
  const data = events.data;
  const pages = data ? Math.max(1, Math.ceil(data.count / PAGE_SIZE)) : 1;

  return (
    <FleetLayout>
      <PageHeader title={t("activity.title")} subtitle={t("activity.subtitle")} />
      <div className="mb-4 max-w-full overflow-x-auto">
        <div
          className="inline-flex gap-0.5 rounded-full bg-sand p-[3px]"
          role="radiogroup"
          aria-label={t("activity.show")}
        >
          {(["", ...AUDIT_TYPES] as const).map((k) => (
            <button
              key={k || "all"}
              type="button"
              role="radio"
              aria-checked={type === k}
              onClick={() => {
                setType(k);
                setPage(1);
              }}
              className={`whitespace-nowrap rounded-full px-3.5 py-1.5 text-[13px] font-medium transition ${
                type === k ? "bg-card text-ink shadow-sm" : "text-ink-2 hover:text-ink"
              }`}
            >
              {k ? t(`activity.types.${k}`) : t("common.all")}
            </button>
          ))}
        </div>
      </div>

      {events.error && (
        <div className="mb-4">
          <Notice tone="error">{events.error}</Notice>
        </div>
      )}
      {!data && !events.error && <SkeletonRows rows={6} />}
      {data && data.count === 0 && <EmptyState title={t("activity.emptyTitle")} body={t("activity.emptyBody")} />}
      {data && data.count > 0 && (
        <div className="flex flex-col gap-6">
          {byDay(data.results).map(([label, items]) => (
            <section key={label}>
              <h2 className="mb-2 px-1 text-[13px] font-medium text-muted">{label}</h2>
              <ul className="overflow-hidden rounded-2xl border border-line bg-card shadow-card [&>li+li]:border-t [&>li+li]:border-line">
                {items.map((event) => (
                  <li key={event.id}>
                    <EventRow event={event} />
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
          <p className="px-1 text-[12.5px] text-muted">{t("activity.retention")}</p>
        </div>
      )}
    </FleetLayout>
  );
}
