import { type ReactNode, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { AppShell } from "../../components/Chrome";
import { Notice } from "../../components/kit";
import { Spinner } from "../../components/ui";
import type { Feature, MembershipSummary, Perm } from "../../lib/fleet";
import { day } from "../../lib/format";
import { Link } from "../../lib/Link";
import { navigate, usePath } from "../../lib/router";
import { useSession } from "../../lib/useSession";

const SECTIONS: Array<{ path: string; key: string; perm: Perm | Perm[] | null; feature?: Feature }> = [
  { path: "/fleet/overview", key: "overview", perm: "trips.view_all" },
  { path: "/fleet/trips", key: "trips", perm: ["trips.view_all", "trips.view_own"] },
  { path: "/fleet/alerts", key: "alerts", perm: null },
  { path: "/fleet/vehicles", key: "vehicles", perm: "vehicles.view" },
  { path: "/fleet/drivers", key: "drivers", perm: "drivers.view" },
  { path: "/fleet/routes", key: "routes", perm: "trips.view_all" },
  { path: "/fleet/members", key: "members", perm: "members.view" },
  { path: "/fleet/reports", key: "reports", perm: "reports.view", feature: "reports" },
  { path: "/fleet/activity", key: "activity", perm: "audit.view", feature: "audit" },
  { path: "/fleet/billing", key: "billing", perm: "billing.manage" },
  { path: "/fleet/settings", key: "settings", perm: null },
];

/** Under the company name: the plan, and for owners how long a trial or a late payment has left. */
function PlanLine({ m, owner }: { m: MembershipSummary; owner: boolean }) {
  const { t } = useTranslation();
  const name = t(`billing.plans.${m.plan.code}`);
  if (m.plan.state === "trial" && m.plan.trial_ends_at) {
    const text = t("billing.trialUntil", { plan: name, date: day(m.plan.trial_ends_at) });
    return owner ? (
      <Link to="/fleet/billing" className="text-[12px] text-accent hover:underline">
        {text}
      </Link>
    ) : (
      <span className="text-[12px] text-muted">{text}</span>
    );
  }
  if (m.plan.state === "grace" && owner) {
    return (
      <Link to="/fleet/billing" className="text-[12px] font-medium text-alert-ink hover:underline">
        {t("billing.state.grace")}
      </Link>
    );
  }
  return <span className="text-[12px] text-muted">{t("billing.planName", { plan: name })}</span>;
}

function OrgSwitcher() {
  const { t } = useTranslation();
  const { memberships, active, setActive } = useSession();
  if (memberships.length < 2) return null;
  return (
    <select
      aria-label={t("org.switch")}
      value={active?.organization.id}
      onChange={(e) => setActive(e.target.value)}
      className="h-9 max-w-[180px] truncate rounded-lg border border-line-2 bg-panel px-2 text-[13px] font-medium hover:border-ink-2"
    >
      {memberships.map((m) => (
        <option key={m.organization.id} value={m.organization.id}>
          {m.organization.name}
        </option>
      ))}
    </select>
  );
}

export function FleetLayout({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const { status, user, active, can, has } = useSession();
  const path = usePath();

  useEffect(() => {
    if (status !== "ready") return;
    if (!user) navigate(`/login?next=${encodeURIComponent(path)}`, { replace: true });
    else if (!active) navigate("/onboarding", { replace: true });
  }, [status, user, active, path]);

  if (status === "offline") {
    return (
      <AppShell>
        <main className="mx-auto max-w-lg px-4 py-12">
          <Notice tone="error">{t("errors.offline")}</Notice>
        </main>
      </AppShell>
    );
  }
  if (!user || !active) {
    return (
      <div className="grid min-h-dvh place-items-center bg-paper">
        <Spinner />
      </div>
    );
  }

  const allowed = SECTIONS.filter(
    (s) =>
      (s.perm === null || (Array.isArray(s.perm) ? s.perm.some(can) : can(s.perm))) && (!s.feature || has(s.feature)),
  );
  return (
    <AppShell nav={<OrgSwitcher />}>
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 md:flex-row md:px-6 md:py-8">
        <aside className="md:w-52 md:shrink-0">
          <div className="mb-3 hidden md:block">
            <p className="truncate font-display text-[17px] font-semibold">{active.organization.name}</p>
            <p className="text-[12px] text-muted">{t(`roles.${active.role}.name`)}</p>
            <PlanLine m={active} owner={can("billing.manage")} />
          </div>
          <nav
            aria-label={t("nav.fleet")}
            className="-mx-4 flex gap-1 overflow-x-auto px-4 pb-1 md:mx-0 md:flex-col md:overflow-visible md:px-0"
          >
            {allowed.map((s) => {
              const current = path.startsWith(s.path);
              return (
                <Link
                  key={s.path}
                  to={s.path}
                  aria-current={current ? "page" : undefined}
                  className={`whitespace-nowrap rounded-lg px-3 py-2 font-medium transition ${
                    current ? "bg-sand text-ink" : "text-ink-2 hover:bg-hover hover:text-ink"
                  }`}
                >
                  {t(`fleet.nav.${s.key}`)}
                </Link>
              );
            })}
          </nav>
        </aside>
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </AppShell>
  );
}
