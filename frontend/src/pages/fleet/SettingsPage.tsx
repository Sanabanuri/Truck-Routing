import { type FormEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Card, Notice, PageHeader, SelectField, TextField } from "../../components/kit";
import { ApiError } from "../../lib/api";
import { APPROVAL_FROM, type AlertSettings, type ApprovalFrom, fleetApi } from "../../lib/fleet";
import { PushControl } from "../../components/PushControl";
import { Toggle } from "../../components/ui";
import { levelKey } from "../../lib/alerts";
import { REGION_CODES } from "../../lib/regions";
import { navigate } from "../../lib/router";
import { useSession } from "../../lib/useSession";
import type { RegionCode } from "../../types";
import { FleetLayout } from "./FleetLayout";
import { Integrations } from "./Integrations";

function OrgForm() {
  const { t } = useTranslation();
  const { active, can, has, refresh } = useSession();
  const org = active!.organization;
  const approvalsOnPlan = has("approvals");
  const [name, setName] = useState(org.name);
  const [region, setRegion] = useState<RegionCode>(org.region);
  const [approvalFrom, setApprovalFrom] = useState<ApprovalFrom>(org.approval_from ?? 0);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const editable = can("org.manage");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setSaved(false);
    setError(null);
    try {
      await fleetApi.updateOrg(org.id, { name: name.trim(), region, approval_from: approvalFrom });
      await refresh();
      setSaved(true);
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{t("settings.organization")}</h2>
      <form onSubmit={submit} className="mt-4 grid gap-3.5 sm:grid-cols-2" noValidate>
        {error && Object.keys(error.fields).length === 0 && (
          <div className="sm:col-span-2">
            <Notice tone="error">{error.message}</Notice>
          </div>
        )}
        <fieldset disabled={!editable} className="contents">
          <TextField
            label={t("org.name")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={120}
            error={error?.fields.name}
          />
          <SelectField
            label={t("org.region")}
            value={region}
            onChange={(e) => setRegion(e.target.value as RegionCode)}
            hint={t("org.regionHint")}
          >
            {REGION_CODES.map((c) => (
              <option key={c} value={c}>
                {t(`regions.${c}`)}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={t("org.approvalFrom")}
            value={approvalFrom}
            onChange={(e) => setApprovalFrom(Number(e.target.value) as ApprovalFrom)}
            hint={approvalsOnPlan ? t("org.approvalFromHint") : t("billing.notOnPlanShort", { plan: t("billing.plans.business") })}
            disabled={!approvalsOnPlan && approvalFrom === 0}
            error={error?.fields.approval_from}
            className="sm:col-span-2"
          >
            {APPROVAL_FROM.map((v) => (
              <option key={v} value={v}>
                {t(`org.approvalFromOption.${v}`)}
              </option>
            ))}
          </SelectField>
        </fieldset>
        {editable && (
          <div className="flex items-center gap-3 sm:col-span-2">
            <Button type="submit" variant="primary" busy={busy} disabled={!name.trim()}>
              {t("common.save")}
            </Button>
            {saved && <span className="text-[13px] text-sign">{t("common.saved")}</span>}
          </div>
        )}
      </form>
    </Card>
  );
}

/** Owners can take a copy of everything the company has stored with us. */
function DataExport() {
  const { t } = useTranslation();
  const { active, can } = useSession();
  if (!can("org.manage")) return null;
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="max-w-md">
          <h2 className="font-display text-lg font-semibold">{t("settings.export.title")}</h2>
          <p className="mt-1 text-[13.5px] text-muted">{t("settings.export.body")}</p>
        </div>
        <a
          href={fleetApi.exportUrl(active!.organization.id)}
          download
          className="inline-flex h-9 items-center rounded-full border border-line-2 bg-card px-4 text-[14px] font-medium transition hover:bg-hover"
        >
          {t("settings.export.action")}
        </a>
      </div>
    </Card>
  );
}

function DangerZone() {
  const { t } = useTranslation();
  const { active, can, refresh } = useSession();
  const org = active!.organization;
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState<"leave" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (kind: "leave" | "delete", fn: () => Promise<void>) => {
    setBusy(kind);
    setError(null);
    try {
      await fn();
      await refresh();
      navigate("/fleet", { replace: true });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card className="border-alert-line">
      <h2 className="font-display text-lg font-semibold text-danger">{t("settings.danger")}</h2>
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      <div className="mt-4 flex flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-semibold">{t("settings.leave")}</p>
            <p className="text-[13px] text-muted">{t("settings.leaveBody")}</p>
          </div>
          <Button
            busy={busy === "leave"}
            onClick={() =>
              window.confirm(t("settings.leaveConfirm", { org: org.name })) &&
              run("leave", () => fleetApi.leaveOrg(org.id))
            }
          >
            {t("settings.leave")}
          </Button>
        </div>
        {can("org.manage") && (
          <form
            className="flex flex-col gap-3 border-t border-line pt-5"
            onSubmit={(e) => {
              e.preventDefault();
              void run("delete", () => fleetApi.deleteOrg(org.id, confirm));
            }}
          >
            <div>
              <p className="font-semibold">{t("settings.delete")}</p>
              <p className="text-[13px] text-muted">{t("settings.deleteBody")}</p>
            </div>
            <TextField
              label={t("settings.typeName", { name: org.name })}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              autoComplete="off"
            />
            <Button
              type="submit"
              variant="danger"
              busy={busy === "delete"}
              disabled={confirm !== org.name}
              className="self-start"
            >
              {t("settings.deleteButton")}
            </Button>
          </form>
        )}
      </div>
    </Card>
  );
}

/** The signed-in member's own alert settings in this organization: email, and notifications on this device. */
function AlertSettingsForm() {
  const { t } = useTranslation();
  const { active } = useSession();
  const orgId = active!.organization.id;
  const [value, setValue] = useState<AlertSettings | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fleetApi.alerts.settings(orgId).then(setValue, (e: Error) => setError(e.message));
  }, [orgId]);

  const save = async (next: AlertSettings) => {
    const before = value;
    setValue(next);
    setState("saving");
    setError(null);
    try {
      setValue(await fleetApi.alerts.saveSettings(orgId, next));
      setState("saved");
    } catch (e) {
      setValue(before);
      setError((e as Error).message);
      setState("idle");
    }
  };

  return (
    <Card>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-display text-lg font-semibold">{t("settings.alertsTitle")}</h2>
        {state === "saved" && <span className="text-[13px] text-sign">{t("common.saved")}</span>}
      </div>
      <p className="mt-1 max-w-prose text-[13.5px] text-muted">{t("settings.alertsBody")}</p>
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      {value && (
        <div className="mt-4 grid gap-4 sm:grid-cols-2 sm:items-end">
          <Toggle checked={value.email} onChange={(email) => save({ ...value, email })}>
            {t("settings.alertsEmail")}
          </Toggle>
          <SelectField
            label={t("settings.alertsLevel")}
            value={value.email_level}
            disabled={!value.email || state === "saving"}
            onChange={(e) => save({ ...value, email_level: Number(e.target.value) })}
          >
            {[1, 2, 3, 4].map((lvl) => (
              <option key={lvl} value={lvl}>
                {t("settings.alertsFrom", { level: t(`risk.${levelKey(lvl)}`) })}
              </option>
            ))}
          </SelectField>
          <div className="sm:col-span-2">
            <Toggle checked={value.digest} onChange={(digest) => save({ ...value, digest })}>
              {t("settings.alertsDigest")}
            </Toggle>
            <p className="mt-1 ps-10 text-[13px] text-muted">{t("settings.alertsDigestHint")}</p>
          </div>
        </div>
      )}
      <div className="mt-5 border-t border-line pt-5">
        <PushControl />
        {value && (
          <div className="mt-4">
            <Toggle checked={value.push} onChange={(on) => save({ ...value, push: on })}>
              {t("push.companyToggle")}
            </Toggle>
          </div>
        )}
      </div>
    </Card>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const { active } = useSession();
  return (
    <FleetLayout>
      <PageHeader title={t("fleet.nav.settings")} subtitle={t("settings.subtitle")} />
      {active && (
        <div className="flex flex-col gap-5">
          <OrgForm key={active.organization.id} />
          <AlertSettingsForm key={`a-${active.organization.id}`} />
          <Integrations key={`i-${active.organization.id}`} />
          <DataExport key={`e-${active.organization.id}`} />
          <DangerZone key={`d-${active.organization.id}`} />
        </div>
      )}
    </FleetLayout>
  );
}
