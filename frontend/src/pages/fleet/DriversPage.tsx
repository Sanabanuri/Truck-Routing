import { type FormEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Badge,
  Button,
  EmptyState,
  Modal,
  Notice,
  PageHeader,
  SelectField,
  SkeletonRows,
  Table,
  TextField,
} from "../../components/kit";
import { Toggle } from "../../components/ui";
import { ApiError } from "../../lib/api";
import { DRIVER_LANGUAGES, type Driver, type DriverLanguage, type Member, fleetApi } from "../../lib/fleet";
import { useSession } from "../../lib/useSession";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

function DriverEditor({
  driver,
  onClose,
  onSaved,
}: {
  driver: Driver | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const { active, can } = useSession();
  const orgId = active?.organization.id ?? "";
  const [name, setName] = useState(driver?.name ?? "");
  const [phone, setPhone] = useState(driver?.phone ?? "");
  const [language, setLanguage] = useState<DriverLanguage>(driver?.language ?? "ur");
  const [optIn, setOptIn] = useState(Boolean(driver?.whatsapp_opt_in_at));
  const [membership, setMembership] = useState<string>(driver?.membership ? String(driver.membership) : "");
  const [members, setMembers] = useState<Member[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    if (can("members.view")) fleetApi.members(orgId).then(setMembers, () => setMembers([]));
  }, [orgId, can]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body = {
      name: name.trim(),
      phone: phone.trim(),
      language,
      // Consent belongs to a number: changing the number asks for it again.
      whatsapp_opt_in: optIn && Boolean(phone.trim()),
      membership: membership ? Number(membership) : null,
    };
    try {
      if (driver) await fleetApi.drivers.update(orgId, driver.id, body);
      else await fleetApi.drivers.create(orgId, { ...body, is_active: true });
      onSaved();
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={driver ? t("drivers.edit") : t("drivers.add")}
      footer={
        <>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="submit" form="driver-form" variant="primary" busy={busy}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <form id="driver-form" onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        {error && Object.keys(error.fields).length === 0 && <Notice tone="error">{error.message}</Notice>}
        <TextField
          label={t("drivers.fields.name")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          error={error?.fields.name}
          autoFocus
          required
        />
        <TextField
          label={t("drivers.fields.phone")}
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          type="tel"
          inputMode="tel"
          autoComplete="off"
          placeholder="+923001234567"
          hint={t("drivers.phoneHint")}
          error={error?.fields.phone}
          dir="ltr"
        />
        <SelectField
          label={t("drivers.languageLabel")}
          value={language}
          onChange={(e) => setLanguage(e.target.value as DriverLanguage)}
          hint={t("drivers.languageHint")}
          error={error?.fields.language}
        >
          {DRIVER_LANGUAGES.map((l) => (
            <option key={l} value={l}>
              {t(`drivers.languages.${l}`)}
            </option>
          ))}
        </SelectField>
        <div className="rounded-xl border border-line bg-panel px-3.5 py-3">
          <Toggle checked={optIn && Boolean(phone.trim())} onChange={setOptIn}>
            {t("drivers.whatsapp")}
          </Toggle>
          <p className="mt-1.5 text-[12.5px] text-muted">
            {phone.trim() ? t("drivers.whatsappHint") : t("drivers.whatsappNeedsPhone")}
          </p>
          {error?.fields.whatsapp_opt_in && (
            <p className="mt-1 text-[12.5px] text-danger">{error.fields.whatsapp_opt_in}</p>
          )}
        </div>
        {members && (
          <SelectField
            label={t("drivers.fields.login")}
            value={membership}
            onChange={(e) => setMembership(e.target.value)}
            hint={t("drivers.loginHint")}
            error={error?.fields.membership}
          >
            <option value="">{t("drivers.noLogin")}</option>
            {members.map((m) => (
              <option key={m.id} value={m.id}>
                {m.user.full_name ? `${m.user.full_name} — ${m.user.email}` : m.user.email}
              </option>
            ))}
          </SelectField>
        )}
        <p className="text-[12px] text-muted">{t("drivers.privacy")}</p>
      </form>
    </Modal>
  );
}

export function DriversPage() {
  const { t } = useTranslation();
  const { can } = useSession();
  const { data, error, reload, orgId } = useOrgData((org, signal) => fleetApi.drivers.list(org, "", signal));
  const [editing, setEditing] = useState<Driver | "new" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const manage = can("fleet.manage");

  const act = async (fn: () => Promise<unknown>) => {
    setActionError(null);
    try {
      await fn();
      reload();
    } catch (e) {
      setActionError((e as Error).message);
    }
  };

  return (
    <FleetLayout>
      <PageHeader
        title={t("fleet.nav.drivers")}
        subtitle={t("drivers.subtitle")}
        actions={
          manage && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              {t("drivers.add")}
            </Button>
          )
        }
      />
      {(error || actionError) && (
        <div className="mb-4">
          <Notice tone="error">{error ?? actionError}</Notice>
        </div>
      )}
      {!data && !error && <SkeletonRows />}
      {data && data.length === 0 && (
        <EmptyState
          title={t("drivers.emptyTitle")}
          body={t("drivers.emptyBody")}
          action={
            manage && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t("drivers.add")}
              </Button>
            )
          }
        />
      )}
      {data && data.length > 0 && (
        <Table
          head={[
            t("drivers.fields.name"),
            t("drivers.fields.phone"),
            t("drivers.fields.login"),
            t("common.status"),
            "",
          ]}
        >
          {data.map((d) => (
            <tr key={d.id} className={d.is_active ? "" : "text-muted"}>
              <td className="px-4 py-3 font-medium">{d.name}</td>
              <td className="px-4 py-3 tabular-nums">
                {d.phone ? (
                  <span className="flex flex-wrap items-center gap-2">
                    <a href={`tel:${d.phone}`} dir="ltr" className="hover:underline">
                      {d.phone}
                    </a>
                    {d.whatsapp_opt_in_at && <Badge tone="green">{t("drivers.whatsappOn")}</Badge>}
                  </span>
                ) : (
                  "—"
                )}
              </td>
              <td className="px-4 py-3 text-[13px] text-ink-2">
                <bdi dir="ltr">{d.member_email ?? "—"}</bdi>
              </td>
              <td className="px-4 py-3">
                <Badge tone={d.is_active ? "green" : "neutral"}>
                  {d.is_active ? t("common.active") : t("common.archived")}
                </Badge>
              </td>
              <td className="px-4 py-3 text-end">
                {manage && (
                  <div className="flex justify-end gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(d)}>
                      {t("common.edit")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => act(() => fleetApi.drivers.update(orgId, d.id, { is_active: !d.is_active }))}
                    >
                      {d.is_active ? t("common.archive") : t("common.restore")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-danger"
                      onClick={() =>
                        window.confirm(t("drivers.confirmDelete", { name: d.name })) &&
                        act(() => fleetApi.drivers.remove(orgId, d.id))
                      }
                    >
                      {t("common.delete")}
                    </Button>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {editing && (
        <DriverEditor
          key={editing === "new" ? "new" : editing.id}
          driver={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
    </FleetLayout>
  );
}
