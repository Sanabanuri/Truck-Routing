import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge, Button, Card, Modal, Notice, PageHeader, SkeletonRows, Table } from "../../components/kit";
import {
  type Billing,
  type CheckoutResult,
  FEATURES,
  type Invoice,
  LIMITS,
  type LimitKind,
  type PlanInfo,
  fleetApi,
} from "../../lib/fleet";
import { day, money, num } from "../../lib/format";
import { useSession } from "../../lib/useSession";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

/** Plans a company can see side by side; Enterprise is agreed with us, not bought here. */
const SHOWN = ["free", "starter", "business"] as const;

function Check({ on }: { on: boolean }) {
  return on ? (
    <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden>
      <path d="M3.5 8.5l3 3 6-7" strokeLinecap="round" strokeLinejoin="round" className="text-sign" />
    </svg>
  ) : (
    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden>
      <path d="M4 8h8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" className="text-line-2" />
    </svg>
  );
}

function Meter({ kind, used, limit }: { kind: LimitKind; used: number; limit: number | null }) {
  const { t } = useTranslation();
  const share = limit ? Math.min(1, used / limit) : 0;
  const tone = share >= 1 ? "bg-danger" : share >= 0.8 ? "bg-amber" : "bg-accent";
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-[13px]">
        <span className="text-ink-2">{t(`billing.usage.${kind}`)}</span>
        <span className="tabular-nums">
          {limit === null
            ? t("billing.usage.noLimit", { used: num(used) })
            : t("billing.usage.of", { used: num(used), limit: num(limit) })}
        </span>
      </div>
      <div
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-sand"
        role="meter"
        aria-label={t(`billing.usage.${kind}`)}
        aria-valuemin={0}
        aria-valuemax={limit ?? used}
        aria-valuenow={used}
      >
        {limit !== null && <div className={`h-full rounded-full ${tone}`} style={{ width: `${share * 100}%` }} />}
      </div>
    </div>
  );
}

function Current({ data, onCancel }: { data: Billing; onCancel: () => Promise<void> }) {
  const { t } = useTranslation();
  const sub = data.subscription;
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const shown = sub.state === "expired" ? "free" : sub.plan;
  const end = sub.current_period_end ? day(sub.current_period_end) : "";
  const line =
    sub.state === "trial" && sub.trial_ends_at
      ? t("billing.line.trial", { date: day(sub.trial_ends_at) })
      : sub.state === "grace"
        ? t("billing.line.grace", { date: end })
        : sub.state === "expired"
          ? t("billing.line.expired", { plan: t(`billing.plans.${sub.plan}`) })
          : sub.status === "cancelled"
            ? t("billing.line.cancelled", { date: end })
            : sub.plan !== "free" && end
              ? t("billing.line.renews", { date: end })
              : t("billing.line.free");
  const badge =
    sub.state === "trial" ? (
      <Badge tone="blue">{t("billing.state.trial")}</Badge>
    ) : sub.state === "grace" ? (
      <Badge tone="red">{t("billing.state.grace")}</Badge>
    ) : sub.status === "cancelled" && sub.state === "active" ? (
      <Badge>{t("billing.state.cancelled")}</Badge>
    ) : null;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[13px] text-muted">{t("billing.current")}</p>
          <div className="mt-1 flex items-center gap-2">
            <h2 className="font-display text-[22px] font-semibold">{t(`billing.plans.${shown}`)}</h2>
            {badge}
          </div>
          <p className="mt-1 text-[13.5px] text-ink-2">{line}</p>
        </div>
        {sub.status === "active" && sub.state !== "expired" && !confirming && (
          <Button variant="ghost" size="sm" onClick={() => setConfirming(true)}>
            {t("billing.cancel.action")}
          </Button>
        )}
      </div>
      {confirming && (
        <div className="mt-4 rounded-xl border border-line bg-sand px-4 py-3">
          <p className="text-[13.5px]">{t("billing.cancel.confirm", { date: end })}</p>
          <div className="mt-3 flex gap-2">
            <Button
              variant="danger"
              size="sm"
              busy={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await onCancel();
                  setConfirming(false);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {t("billing.cancel.yes")}
            </Button>
            <Button size="sm" onClick={() => setConfirming(false)}>
              {t("billing.cancel.keep")}
            </Button>
          </div>
        </div>
      )}
      <div className="mt-6 grid gap-5 sm:grid-cols-3">
        {LIMITS.map((k) => (
          <Meter key={k} kind={k} used={data.usage[k].used} limit={data.usage[k].limit} />
        ))}
      </div>
    </Card>
  );
}

function PlanCard({
  plan,
  current,
  trucks,
  onChoose,
}: {
  plan: PlanInfo;
  current: boolean;
  trucks: number;
  onChoose?: () => void;
}) {
  const { t } = useTranslation();
  const price = plan.price;
  return (
    <section
      className={`flex flex-col rounded-2xl border bg-card p-5 shadow-card ${current ? "border-ink" : "border-line"}`}
      aria-label={t(`billing.plans.${plan.code}`)}
    >
      <div className="flex h-6 items-center justify-between gap-2">
        <h3 className="text-[15px] font-semibold">{t(`billing.plans.${plan.code}`)}</h3>
        {current && <Badge tone="ink">{t("billing.yourPlan")}</Badge>}
      </div>
      <p className="mt-3 flex flex-wrap items-baseline gap-x-1.5">
        <span className="font-display text-[28px] font-semibold leading-none tabular-nums">
          {price?.unit_amount ? money(price.unit_amount, price.currency) : t("billing.free")}
        </span>
        {price?.unit_amount ? (
          <span className="whitespace-nowrap text-[13px] text-muted">{t("billing.perTruck")}</span>
        ) : null}
      </p>
      <p className="mt-1.5 min-h-10 text-[12.5px] leading-5 text-muted">
        {price?.amount
          ? t("billing.estimate", { amount: money(price.amount, price.currency), trucks: num(trucks) })
          : t(`billing.blurb.${plan.code}`)}
      </p>

      <ul className="mt-4 flex flex-col gap-1.5 border-t border-line pt-4 text-[13px]">
        {LIMITS.map((k) => (
          <li key={k} className="text-ink-2">
            {plan.limits[k] === null
              ? t(`billing.limit.${k}Unlimited`)
              : t(`billing.limit.${k}`, { n: num(plan.limits[k] as number) })}
          </li>
        ))}
      </ul>
      <ul className="mt-3 flex flex-col gap-1.5 text-[13px]">
        {FEATURES.map((f) => {
          const on = plan.features.includes(f);
          return (
            <li key={f} className={`flex items-center gap-2 ${on ? "" : "text-muted"}`}>
              <Check on={on} />
              <span>{t(`billing.feature.${f}`)}</span>
              <span className="sr-only">{on ? t("billing.included") : t("billing.notIncluded")}</span>
            </li>
          );
        })}
      </ul>
      <div className="mt-auto pt-5">
        {onChoose && !current && (
          <Button variant={plan.code === "business" ? "primary" : "secondary"} className="w-full" onClick={onChoose}>
            {t("billing.choose", { plan: t(`billing.plans.${plan.code}`) })}
          </Button>
        )}
        {onChoose && current && (
          <Button className="w-full" onClick={onChoose}>
            {t("billing.renew")}
          </Button>
        )}
      </div>
    </section>
  );
}

function CheckoutDialog({
  orgId,
  plan,
  gateways,
  onClose,
  onPaid,
}: {
  orgId: string;
  plan: PlanInfo | null;
  gateways: Billing["gateways"];
  onClose: () => void;
  onPaid: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [gateway, setGateway] = useState(gateways[0]?.code ?? "");
  const [result, setResult] = useState<CheckoutResult | null>(null);
  const [paid, setPaid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const price = plan?.price;

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const create = () =>
    run(async () => {
      setResult(await fleetApi.billing.checkout(orgId, plan!.code, gateway));
    });
  const pay = () =>
    run(async () => {
      await fleetApi.billing.sandboxPay(orgId, result!.invoice.number);
      setPaid(true);
      await onPaid();
    });

  const invoice = result?.invoice;
  const footer = paid ? (
    <Button variant="primary" onClick={onClose}>
      {t("common.close")}
    </Button>
  ) : !result ? (
    <>
      <Button onClick={onClose}>{t("common.cancel")}</Button>
      <Button variant="primary" busy={busy} disabled={!gateway} onClick={create}>
        {t("billing.checkout.create")}
      </Button>
    </>
  ) : result.checkout.kind === "sandbox" ? (
    <>
      <Button onClick={onClose}>{t("billing.checkout.later")}</Button>
      <Button variant="primary" busy={busy} onClick={pay}>
        {t("billing.checkout.payTest", { amount: money(invoice!.amount, invoice!.currency) })}
      </Button>
    </>
  ) : (
    <Button variant="primary" onClick={onClose}>
      {t("billing.checkout.done")}
    </Button>
  );

  return (
    <Modal
      open={plan !== null}
      onClose={onClose}
      title={plan ? t("billing.checkout.title", { plan: t(`billing.plans.${plan.code}`) }) : ""}
      footer={footer}
    >
      {plan && price?.unit_amount && price.amount && (
        <div className="flex flex-col gap-4">
          {error && <Notice tone="error">{error}</Notice>}
          <dl className="grid grid-cols-[1fr_auto] gap-y-1.5 rounded-xl bg-sand px-4 py-3 text-[13.5px]">
            <dt className="text-ink-2">
              {t("billing.checkout.trucks", { n: num(price.quantity), price: money(price.unit_amount, price.currency) })}
            </dt>
            <dd className="text-end tabular-nums">{money(price.amount, price.currency)}</dd>
            <dt className="text-ink-2">{t("billing.checkout.period")}</dt>
            <dd className="text-end">{t("billing.checkout.days")}</dd>
            <dt className="border-t border-line pt-1.5 font-semibold">{t("billing.checkout.total")}</dt>
            <dd className="border-t border-line pt-1.5 text-end font-semibold tabular-nums">
              {money(price.amount, price.currency)}
            </dd>
          </dl>

          {!result && (
            <fieldset>
              <legend className="mb-2 text-[13px] font-medium text-ink-2">{t("billing.checkout.method")}</legend>
              <div className="flex flex-col gap-2">
                {gateways.map((g) => (
                  <label
                    key={g.code}
                    className="flex cursor-pointer items-center gap-3 rounded-xl border border-line px-3.5 py-3 has-checked:border-ink"
                  >
                    <input
                      type="radio"
                      name="gateway"
                      value={g.code}
                      checked={gateway === g.code}
                      onChange={() => setGateway(g.code)}
                      className="accent-ink"
                    />
                    <span className="flex-1">
                      <span className="block text-[14px] font-medium">{t(`billing.gateway.${g.code}.name`)}</span>
                      <span className="block text-[12.5px] text-muted">{t(`billing.gateway.${g.code}.body`)}</span>
                    </span>
                  </label>
                ))}
              </div>
              {price.quantity <= 1 && <p className="mt-3 text-[12.5px] text-muted">{t("billing.checkout.minimum")}</p>}
            </fieldset>
          )}

          {result && !paid && result.checkout.kind === "instructions" && (
            <div className="flex flex-col gap-3 text-[13.5px]">
              <p>{t("billing.checkout.bankIntro", { number: invoice!.number })}</p>
              <pre className="whitespace-pre-wrap rounded-xl border border-line bg-panel px-4 py-3 font-sans text-[13.5px]">
                {result.checkout.instructions}
              </pre>
              <p className="text-muted">{t("billing.checkout.bankAfter")}</p>
            </div>
          )}
          {result && !paid && result.checkout.kind === "sandbox" && (
            <Notice>{t("billing.checkout.sandboxNote", { number: invoice!.number })}</Notice>
          )}
          {paid && (
            <Notice tone="success">
              {t("billing.checkout.paid", { plan: t(`billing.plans.${plan.code}`), date: day(invoice!.period_end) })}
            </Notice>
          )}
        </div>
      )}
    </Modal>
  );
}

const INVOICE_TONE = { open: "amber", paid: "green", void: "neutral" } as const;

function Invoices({ items, onPay }: { items: Invoice[]; onPay: (inv: Invoice) => void }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  return (
    <section>
      <h2 className="mb-3 text-[15px] font-semibold">{t("billing.invoices.title")}</h2>
      <Table
        head={[
          t("billing.invoices.number"),
          t("billing.invoices.plan"),
          t("billing.invoices.period"),
          t("billing.invoices.amount"),
          t("common.status"),
          "",
        ]}
      >
        {items.map((inv) => (
          <tr key={inv.number}>
            <td className="px-4 py-3 font-medium tabular-nums">
              <bdi>{inv.number}</bdi>
            </td>
            <td className="px-4 py-3">{t(`billing.plans.${inv.plan}`)}</td>
            <td className="px-4 py-3 text-ink-2">
              {t("billing.invoices.range", { from: day(inv.period_start), to: day(inv.period_end) })}
            </td>
            <td className="px-4 py-3 tabular-nums">{money(inv.amount, inv.currency)}</td>
            <td className="px-4 py-3">
              <Badge tone={INVOICE_TONE[inv.status]}>{t(`billing.invoices.status.${inv.status}`)}</Badge>
            </td>
            <td className="px-4 py-3 text-end">
              {inv.status === "open" && inv.gateway === "sandbox" && (
                <Button size="sm" onClick={() => onPay(inv)}>
                  {t("billing.invoices.pay")}
                </Button>
              )}
              {inv.status === "open" && inv.gateway === "bank_transfer" && (
                <span className="text-[12.5px] text-muted">{t("billing.invoices.awaitingTransfer")}</span>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </section>
  );
}

export function BillingPage() {
  const { t } = useTranslation();
  const { can, refresh } = useSession();
  const billing = useOrgData((org, signal) => fleetApi.billing.get(org, signal));
  const [choosing, setChoosing] = useState<PlanInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const data = billing.data;
  const orgId = billing.orgId;

  const after = async () => {
    await refresh(); // the plan and its features live in the session too
    billing.reload();
  };
  const payOpen = async (inv: Invoice) => {
    setError(null);
    try {
      await fleetApi.billing.sandboxPay(orgId, inv.number);
      await after();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (!can("billing.manage")) {
    return (
      <FleetLayout>
        <PageHeader title={t("billing.title")} />
        <Notice>{t("billing.ownersOnly")}</Notice>
      </FleetLayout>
    );
  }

  const current = data ? (data.subscription.state === "expired" ? "free" : data.subscription.plan) : null;
  const trucks = data?.usage.vehicles.used ?? 0;
  return (
    <FleetLayout>
      <PageHeader title={t("billing.title")} subtitle={t("billing.subtitle")} />
      {(billing.error || error) && (
        <div className="mb-4">
          <Notice tone="error">{billing.error ?? error}</Notice>
        </div>
      )}
      {!data && !billing.error && <SkeletonRows rows={4} />}
      {data && (
        <div className="flex flex-col gap-8">
          <Current
            data={data}
            onCancel={async () => {
              await fleetApi.billing.cancel(orgId);
              await after();
            }}
          />

          <section>
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-[15px] font-semibold">{t("billing.plansTitle")}</h2>
              <span className="text-[12.5px] text-muted">{t("billing.pricesIn", { currency: data.currency })}</span>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              {SHOWN.map((code) => {
                const plan = data.plans.find((p) => p.code === code);
                if (!plan) return null;
                const buyable = plan.self_serve && Boolean(plan.price?.unit_amount) && data.gateways.length > 0;
                return (
                  <PlanCard
                    key={code}
                    plan={plan}
                    current={current === code}
                    trucks={trucks}
                    onChoose={buyable ? () => setChoosing(plan) : undefined}
                  />
                );
              })}
            </div>
            <p className="mt-4 text-[13px] text-muted">{t("billing.enterprise")}</p>
          </section>

          <Invoices items={data.invoices} onPay={payOpen} />
          <p className="text-[12.5px] text-muted">{t("billing.taxNote")}</p>
        </div>
      )}
      {data && (
        <CheckoutDialog
          key={choosing?.code ?? "none"}
          orgId={orgId}
          plan={choosing}
          gateways={data.gateways}
          onClose={() => {
            setChoosing(null);
            billing.reload();
          }}
          onPaid={after}
        />
      )}
    </FleetLayout>
  );
}
