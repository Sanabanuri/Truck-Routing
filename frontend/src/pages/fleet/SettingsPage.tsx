import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Card, Notice, PageHeader, SelectField, TextField } from "../../components/kit";
import { ApiError } from "../../lib/api";
import { fleetApi } from "../../lib/fleet";
import { REGION_CODES } from "../../lib/regions";
import { navigate } from "../../lib/router";
import { useSession } from "../../lib/useSession";
import type { RegionCode } from "../../types";
import { FleetLayout } from "./FleetLayout";

function OrgForm() {
  const { t } = useTranslation();
  const { active, can, refresh } = useSession();
  const org = active!.organization;
  const [name, setName] = useState(org.name);
  const [region, setRegion] = useState<RegionCode>(org.region);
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
      await fleetApi.updateOrg(org.id, { name: name.trim(), region });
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

export function SettingsPage() {
  const { t } = useTranslation();
  const { active } = useSession();
  return (
    <FleetLayout>
      <PageHeader title={t("fleet.nav.settings")} subtitle={t("settings.subtitle")} />
      {active && (
        <div className="flex flex-col gap-5">
          <OrgForm key={active.organization.id} />
          <DangerZone key={`d-${active.organization.id}`} />
        </div>
      )}
    </FleetLayout>
  );
}
