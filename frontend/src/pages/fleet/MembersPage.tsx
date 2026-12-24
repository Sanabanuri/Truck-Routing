import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Badge,
  Button,
  Card,
  Notice,
  PageHeader,
  SelectField,
  SkeletonRows,
  Table,
  TextField,
} from "../../components/kit";
import { ApiError } from "../../lib/api";
import { type Invitation, ROLES, type Role, fleetApi } from "../../lib/fleet";
import { day } from "../../lib/format";
import { useSession } from "../../lib/useSession";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

function InviteForm({ onSent }: { onSent: (inv: Invitation) => void }) {
  const { t } = useTranslation();
  const { active } = useSession();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("dispatcher");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const inv = await fleetApi.invite(active.organization.id, { email: email.trim(), role });
      setEmail("");
      onSent(inv);
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{t("members.invite")}</h2>
      <p className="mt-1 text-[13px] text-muted">{t("members.inviteBody")}</p>
      <form onSubmit={submit} className="mt-4 grid items-start gap-3 sm:grid-cols-[1fr_200px_auto]" noValidate>
        <TextField
          label={t("auth.email")}
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={error?.fields.email}
          autoComplete="off"
          dir="ltr"
        />
        <SelectField
          label={t("members.role")}
          value={role}
          onChange={(e) => setRole(e.target.value as Role)}
          error={error?.fields.role}
        >
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {t(`roles.${r}.name`)}
            </option>
          ))}
        </SelectField>
        <Button type="submit" variant="primary" busy={busy} disabled={!email.trim()} className="sm:mt-[26px]">
          {t("members.send")}
        </Button>
        <p className="text-[12.5px] text-ink-2 sm:col-span-3">{t(`roles.${role}.about`)}</p>
        {error && Object.keys(error.fields).length === 0 && (
          <div className="sm:col-span-3">
            <Notice tone="error">{error.message}</Notice>
          </div>
        )}
      </form>
    </Card>
  );
}

export function MembersPage() {
  const { t } = useTranslation();
  const { can, refresh } = useSession();
  const members = useOrgData((org) => fleetApi.members(org));
  const manage = can("members.manage");
  const invitations = useOrgData((org) => (manage ? fleetApi.invitations(org) : Promise.resolve([] as Invitation[])));
  const [notice, setNotice] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const orgId = members.orgId;

  const act = async (fn: () => Promise<unknown>, success?: string) => {
    setNotice(null);
    try {
      await fn();
      if (success) setNotice({ tone: "success", text: success });
      members.reload();
      invitations.reload();
      await refresh(); // the caller's own role may have changed
    } catch (e) {
      setNotice({ tone: "error", text: (e as Error).message });
    }
  };

  return (
    <FleetLayout>
      <PageHeader title={t("fleet.nav.members")} subtitle={t("members.subtitle")} />
      {(members.error || notice) && (
        <div className="mb-4">
          <Notice tone={notice?.tone ?? "error"}>{members.error ?? notice?.text}</Notice>
        </div>
      )}
      <div className="flex flex-col gap-5">
        {manage && (
          <InviteForm
            onSent={(inv) => {
              setNotice({ tone: "success", text: t("members.sent", { email: inv.email }) });
              invitations.reload();
            }}
          />
        )}
        {!members.data && !members.error && <SkeletonRows rows={3} />}
        {members.data && (
          <Table head={[t("members.person"), t("members.role"), t("members.since"), ""]}>
            {members.data.map((m) => (
              <tr key={m.id}>
                <td className="px-4 py-3">
                  <p className="font-medium">
                    {m.user.full_name || m.user.email.split("@")[0]}
                    {m.is_you && (
                      <span className="ms-2">
                        <Badge>{t("members.you")}</Badge>
                      </span>
                    )}
                  </p>
                  <p className="text-[12.5px] text-muted">
                    <bdi dir="ltr">{m.user.email}</bdi>
                  </p>
                </td>
                <td className="px-4 py-3">
                  {manage ? (
                    <select
                      aria-label={t("members.roleFor", { who: m.user.email })}
                      value={m.role}
                      onChange={(e) =>
                        act(() => fleetApi.setRole(orgId, m.id, e.target.value as Role), t("members.roleChanged"))
                      }
                      className="h-8 rounded-md border border-line-2 bg-card px-2 text-[13px]"
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {t(`roles.${r}.name`)}
                        </option>
                      ))}
                    </select>
                  ) : (
                    t(`roles.${m.role}.name`)
                  )}
                </td>
                <td className="px-4 py-3 text-[13px] text-muted">{day(m.created_at)}</td>
                <td className="px-4 py-3 text-end">
                  {manage && !m.is_you && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-danger"
                      onClick={() =>
                        window.confirm(t("members.confirmRemove", { who: m.user.email })) &&
                        act(() => fleetApi.removeMember(orgId, m.id), t("members.removed"))
                      }
                    >
                      {t("members.remove")}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
        {manage && invitations.data && invitations.data.length > 0 && (
          <section>
            <h2 className="mb-2 font-display text-lg font-semibold">{t("members.pending")}</h2>
            <Table head={[t("auth.email"), t("members.role"), t("members.expires"), ""]}>
              {invitations.data.map((inv) => (
                <tr key={inv.id}>
                  <td className="px-4 py-3">
                    <bdi dir="ltr">{inv.email}</bdi>
                  </td>
                  <td className="px-4 py-3">{t(`roles.${inv.role}.name`)}</td>
                  <td className="px-4 py-3 text-[13px]">
                    {inv.expired ? (
                      <Badge tone="red">{t("members.expired")}</Badge>
                    ) : (
                      <span className="text-muted">{day(inv.expires_at)}</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-end">
                    <div className="flex justify-end gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          act(() => fleetApi.resendInvite(orgId, inv.id), t("members.sent", { email: inv.email }))
                        }
                      >
                        {t("members.resend")}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        className="text-danger"
                        onClick={() => act(() => fleetApi.revokeInvite(orgId, inv.id))}
                      >
                        {t("members.revoke")}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          </section>
        )}
        <Card>
          <h2 className="font-display text-lg font-semibold">{t("members.rolesTitle")}</h2>
          <dl className="mt-3 grid gap-3 sm:grid-cols-2">
            {ROLES.map((r) => (
              <div key={r}>
                <dt className="font-semibold">{t(`roles.${r}.name`)}</dt>
                <dd className="text-[13px] text-muted">{t(`roles.${r}.about`)}</dd>
              </div>
            ))}
          </dl>
        </Card>
      </div>
    </FleetLayout>
  );
}
