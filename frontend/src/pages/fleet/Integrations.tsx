/**
 * API keys and webhooks, for owners. A key or a signing secret is shown once,
 * right after it is made, with a copy button; after that only its prefix shows.
 */
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge, Button, Card, Modal, Notice, SelectField, TextField } from "../../components/kit";
import { Toggle } from "../../components/ui";
import { ApiError } from "../../lib/api";
import { type ApiKey, type ApiKeyAccess, WEBHOOK_EVENTS, type Webhook, type WebhookEvent, fleetApi } from "../../lib/fleet";
import { ago } from "../../lib/format";
import { Link } from "../../lib/Link";
import { useSession } from "../../lib/useSession";

function Secret({ value, label }: { value: string; label: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <div className="rounded-xl border border-line bg-paper p-3">
      <p className="text-[12.5px] font-medium text-ink-2">{label}</p>
      <div className="mt-1.5 flex items-center gap-2">
        <code dir="ltr" className="min-w-0 flex-1 select-all break-all font-mono text-[12.5px] text-ink">
          {value}
        </code>
        <Button
          size="sm"
          onClick={() => {
            void navigator.clipboard?.writeText(value).then(() => setCopied(true));
          }}
        >
          {copied ? t("integrations.copied") : t("integrations.copy")}
        </Button>
      </div>
      <p className="mt-2 text-[12px] text-muted">{t("integrations.onlyOnce")}</p>
    </div>
  );
}

function Keys({ orgId }: { orgId: string }) {
  const { t } = useTranslation();
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [access, setAccess] = useState<ApiKeyAccess>("read");
  const [made, setMade] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => fleetApi.apiKeys.list(orgId).then(setKeys, (e: Error) => setError(e.message)), [orgId]);
  useEffect(() => {
    void load();
  }, [load]);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fleetApi.apiKeys.create(orgId, { name: name.trim(), access });
      setMade(res.key);
      setName("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (key: ApiKey) => {
    setError(null);
    try {
      await fleetApi.apiKeys.revoke(orgId, key.id);
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const live = keys?.filter((k) => !k.revoked_at) ?? [];
  return (
    <section>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-[15px] font-semibold">{t("integrations.keysTitle")}</h3>
        <Button size="sm" onClick={() => (setMade(null), setOpen(true))}>
          {t("integrations.newKey")}
        </Button>
      </div>
      <p className="mt-0.5 text-[13px] text-muted">{t("integrations.keysBody")}</p>
      {error && !open && (
        <div className="mt-2">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      {live.length > 0 && (
        <ul className="mt-3 overflow-hidden rounded-xl border border-line [&>li+li]:border-t [&>li+li]:border-line">
          {live.map((k) => (
            <li key={k.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="text-[14px] font-medium">
                  {k.name}{" "}
                  <Badge tone={k.access === "write" ? "amber" : "neutral"}>{t(`integrations.access.${k.access}`)}</Badge>
                </p>
                <p className="text-[12.5px] text-muted">
                  <code dir="ltr" className="font-mono">
                    {k.prefix}…
                  </code>
                  {" · "}
                  {k.last_used_at ? t("integrations.used", { when: ago(k.last_used_at) }) : t("integrations.neverUsed")}
                </p>
              </div>
              <Button size="sm" variant="ghost" onClick={() => revoke(k)}>
                {t("integrations.revoke")}
              </Button>
            </li>
          ))}
        </ul>
      )}
      <Modal open={open} title={made ? t("integrations.keyReady") : t("integrations.newKey")} onClose={() => setOpen(false)}>
        <div>
          {made ? (
            <div className="flex flex-col gap-3">
              <Secret value={made} label={t("integrations.yourKey")} />
              <p className="text-[13px] text-ink-2">{t("integrations.keyUse")}</p>
              <code dir="ltr" className="block rounded-lg bg-sand px-3 py-2 font-mono text-[12px] text-ink-2">
                curl -H "Authorization: Bearer {made.slice(0, 18)}…" {window.location.origin}/api/v1/trips
              </code>
              <Button variant="primary" onClick={() => setOpen(false)}>
                {t("integrations.done")}
              </Button>
            </div>
          ) : (
            <form onSubmit={create} className="flex flex-col gap-4">
              <TextField
                label={t("integrations.keyName")}
                placeholder={t("integrations.keyNamePlaceholder")}
                value={name}
                maxLength={60}
                required
                onChange={(e) => setName(e.target.value)}
              />
              <SelectField
                label={t("integrations.accessLabel")}
                value={access}
                onChange={(e) => setAccess(e.target.value as ApiKeyAccess)}
              >
                <option value="read">{t("integrations.access.read")}</option>
                <option value="write">{t("integrations.access.write")}</option>
              </SelectField>
              {error && <Notice tone="error">{error}</Notice>}
              <Button type="submit" variant="primary" busy={busy} disabled={!name.trim()}>
                {t("integrations.makeKey")}
              </Button>
            </form>
          )}
        </div>
      </Modal>
    </section>
  );
}

function Hooks({ orgId }: { orgId: string }) {
  const { t } = useTranslation();
  const [hooks, setHooks] = useState<Webhook[] | null>(null);
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<WebhookEvent[]>(["trip.risk_changed"]);
  const [secret, setSecret] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tested, setTested] = useState<Record<string, { ok: boolean; status: string }>>({});

  const load = useCallback(() => fleetApi.webhooks.list(orgId).then(setHooks, (e: Error) => setError(e.message)), [orgId]);
  useEffect(() => {
    void load();
  }, [load]);

  const run = async (id: string, fn: () => Promise<unknown>) => {
    setBusy(id);
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const create = (e: FormEvent) => {
    e.preventDefault();
    void run("new", async () => {
      const res = await fleetApi.webhooks.create(orgId, { url: url.trim(), events });
      setSecret(res.secret);
      setUrl("");
    });
  };

  const toggleEvent = (ev: WebhookEvent, on: boolean) =>
    setEvents((cur) => (on ? [...cur, ev] : cur.filter((x) => x !== ev)));

  return (
    <section>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-[15px] font-semibold">{t("integrations.hooksTitle")}</h3>
        <Button size="sm" onClick={() => (setSecret(null), setOpen(true))}>
          {t("integrations.newHook")}
        </Button>
      </div>
      <p className="mt-0.5 text-[13px] text-muted">{t("integrations.hooksBody")}</p>
      {error && !open && (
        <div className="mt-2">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      {hooks && hooks.length > 0 && (
        <ul className="mt-3 overflow-hidden rounded-xl border border-line [&>li+li]:border-t [&>li+li]:border-line">
          {hooks.map((h) => (
            <li key={h.id} className="flex flex-col gap-2 px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <code dir="ltr" className="min-w-0 flex-1 truncate font-mono text-[13px]">
                  {h.url}
                </code>
                {!h.is_active && <Badge tone="red">{t("integrations.off")}</Badge>}
              </div>
              <p className="text-[12.5px] text-muted">
                {h.events.map((ev) => t(`integrations.event.${ev}`)).join(" · ")}
              </p>
              <p className="text-[12.5px] text-muted">
                {h.last_delivery_at
                  ? t("integrations.lastDelivery", { when: ago(h.last_delivery_at), status: h.last_status })
                  : t("integrations.noDelivery")}
                {h.failures > 0 && ` · ${t("integrations.failures", { count: h.failures })}`}
              </p>
              {tested[h.id] && (
                <Notice tone={tested[h.id].ok ? "success" : "error"}>
                  {t(tested[h.id].ok ? "integrations.testOk" : "integrations.testFailed", { status: tested[h.id].status })}
                </Notice>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  busy={busy === `t-${h.id}`}
                  onClick={() =>
                    run(`t-${h.id}`, async () => {
                      const res = await fleetApi.webhooks.test(orgId, h.id);
                      setTested((cur) => ({ ...cur, [h.id]: res }));
                    })
                  }
                >
                  {t("integrations.test")}
                </Button>
                <Button
                  size="sm"
                  busy={busy === `a-${h.id}`}
                  onClick={() => run(`a-${h.id}`, () => fleetApi.webhooks.update(orgId, h.id, { is_active: !h.is_active }))}
                >
                  {h.is_active ? t("integrations.pause") : t("integrations.resume")}
                </Button>
                <Button
                  size="sm"
                  busy={busy === `r-${h.id}`}
                  onClick={() =>
                    run(`r-${h.id}`, async () => {
                      const res = await fleetApi.webhooks.rotate(orgId, h.id);
                      setSecret(res.secret);
                      setOpen(true);
                    })
                  }
                >
                  {t("integrations.rotate")}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  busy={busy === `d-${h.id}`}
                  onClick={() => run(`d-${h.id}`, () => fleetApi.webhooks.remove(orgId, h.id))}
                >
                  {t("integrations.delete")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Modal open={open} title={secret ? t("integrations.hookReady") : t("integrations.newHook")} onClose={() => setOpen(false)}>
        <div>
          {secret ? (
            <div className="flex flex-col gap-3">
              <Secret value={secret} label={t("integrations.signingSecret")} />
              <p className="text-[13px] text-ink-2">{t("integrations.verify")}</p>
              <Button variant="primary" onClick={() => setOpen(false)}>
                {t("integrations.done")}
              </Button>
            </div>
          ) : (
            <form onSubmit={create} className="flex flex-col gap-4">
              <TextField
                label={t("integrations.url")}
                placeholder="https://"
                type="url"
                dir="ltr"
                value={url}
                maxLength={500}
                required
                onChange={(e) => setUrl(e.target.value)}
                hint={t("integrations.urlHint")}
              />
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-1 text-[13px] font-medium text-ink-2">{t("integrations.events")}</legend>
                {WEBHOOK_EVENTS.map((ev) => (
                  <Toggle key={ev} checked={events.includes(ev)} onChange={(on) => toggleEvent(ev, on)}>
                    {t(`integrations.event.${ev}`)}
                  </Toggle>
                ))}
              </fieldset>
              {error && <Notice tone="error">{error}</Notice>}
              <Button type="submit" variant="primary" busy={busy === "new"} disabled={!url.trim() || events.length === 0}>
                {t("integrations.addHook")}
              </Button>
            </form>
          )}
        </div>
      </Modal>
    </section>
  );
}

export function Integrations() {
  const { t } = useTranslation();
  const { active, can } = useSession();
  if (!active || !can("org.manage")) return null;
  const included = active.features?.includes("api");
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{t("integrations.title")}</h2>
      <p className="mt-1 max-w-xl text-[13.5px] text-muted">{t("integrations.body")}</p>
      {included ? (
        <div className="mt-5 flex flex-col gap-6">
          <Keys orgId={active.organization.id} />
          <Hooks orgId={active.organization.id} />
        </div>
      ) : (
        <div className="mt-4">
          <Notice>
            {t("integrations.notOnPlan")}{" "}
            <Link to="/fleet/billing" className="font-medium text-accent hover:underline">
              {t("integrations.seePlans")}
            </Link>
          </Notice>
        </div>
      )}
    </Card>
  );
}
