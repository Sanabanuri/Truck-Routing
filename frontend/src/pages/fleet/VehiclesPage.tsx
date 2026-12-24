import { type FormEvent, useState } from "react";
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
import { type FleetVehicle, VEHICLE_KINDS, type VehicleInput, type VehicleKind, fleetApi } from "../../lib/fleet";
import { num, tonnes } from "../../lib/format";
import { useSession } from "../../lib/useSession";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";

const NUMERIC = ["gross_weight_t", "height_m", "axle_count", "axle_load_t", "width_m", "length_m"] as const;
type NumKey = (typeof NUMERIC)[number];

function toForm(
  v: FleetVehicle | null,
): Record<NumKey, string> & { name: string; registration: string; kind: VehicleKind; hazmat: boolean } {
  const s = (n: number | null | undefined) => (n == null ? "" : String(n));
  return {
    name: v?.name ?? "",
    registration: v?.registration ?? "",
    kind: v?.kind ?? "rigid",
    hazmat: v?.hazmat ?? false,
    gross_weight_t: s(v?.gross_weight_t ?? 25),
    height_m: s(v?.height_m ?? 4),
    axle_count: s(v?.axle_count ?? 3),
    axle_load_t: s(v?.axle_load_t),
    width_m: s(v?.width_m),
    length_m: s(v?.length_m),
  };
}

function decimal(v: string): number | null {
  const t = v.trim().replace(",", ".");
  return t === "" ? null : Number(t);
}

function VehicleEditor({
  vehicle,
  open,
  onClose,
  onSaved,
}: {
  vehicle: FleetVehicle | null;
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const { active } = useSession();
  const [form, setForm] = useState(() => toForm(vehicle));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!active) return;
    setBusy(true);
    setError(null);
    const body = {
      name: form.name.trim(),
      registration: form.registration.trim(),
      kind: form.kind,
      hazmat: form.hazmat,
      ...Object.fromEntries(NUMERIC.map((k) => [k, decimal(form[k])])),
    } as Omit<VehicleInput, "is_active">;
    try {
      if (vehicle) await fleetApi.vehicles.update(active.organization.id, vehicle.id, body);
      else await fleetApi.vehicles.create(active.organization.id, { ...body, is_active: true });
      onSaved();
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };

  const numField = (k: NumKey, unit: string, required = false) => (
    <TextField
      key={k}
      label={`${t(`vehicles.fields.${k}`)}${unit ? ` (${unit})` : ""}`}
      value={form[k]}
      onChange={(e) => set(k, e.target.value.replace(/[^\d.,]/g, "").slice(0, 6))}
      inputMode={k === "axle_count" ? "numeric" : "decimal"}
      required={required}
      error={error?.fields[k]}
      dir="ltr"
    />
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={vehicle ? t("vehicles.edit") : t("vehicles.add")}
      wide
      footer={
        <>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="submit" form="vehicle-form" variant="primary" busy={busy}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <form id="vehicle-form" onSubmit={submit} className="grid gap-3.5 sm:grid-cols-2" noValidate>
        {error && Object.keys(error.fields).length === 0 && (
          <div className="sm:col-span-2">
            <Notice tone="error">{error.message}</Notice>
          </div>
        )}
        <TextField
          label={t("vehicles.fields.name")}
          value={form.name}
          onChange={(e) => set("name", e.target.value)}
          maxLength={80}
          error={error?.fields.name}
          placeholder={t("vehicles.namePlaceholder")}
          autoFocus
          required
        />
        <TextField
          label={t("vehicles.fields.registration")}
          value={form.registration}
          onChange={(e) => set("registration", e.target.value.toUpperCase())}
          maxLength={20}
          error={error?.fields.registration}
          placeholder="LES-1234"
          dir="ltr"
          required
        />
        <SelectField
          label={t("vehicles.fields.kind")}
          value={form.kind}
          onChange={(e) => set("kind", e.target.value as VehicleKind)}
        >
          {VEHICLE_KINDS.map((k) => (
            <option key={k} value={k}>
              {t(`vehicles.kinds.${k}`)}
            </option>
          ))}
        </SelectField>
        {numField("gross_weight_t", "t", true)}
        {numField("height_m", "m")}
        {numField("axle_count", "")}
        <details className="sm:col-span-2">
          <summary className="cursor-pointer text-[13px] font-medium text-ink-2">{t("vehicles.more")}</summary>
          <div className="mt-3 grid gap-3.5 sm:grid-cols-3">
            {numField("axle_load_t", "t")}
            {numField("width_m", "m")}
            {numField("length_m", "m")}
          </div>
        </details>
        <div className="sm:col-span-2">
          <Toggle checked={form.hazmat} onChange={(v) => set("hazmat", v)} title={t("form.hazmatHint")}>
            {t("form.hazmat")}
          </Toggle>
        </div>
      </form>
    </Modal>
  );
}

export function VehiclesPage() {
  const { t } = useTranslation();
  const { can } = useSession();
  const { data, error, reload, orgId } = useOrgData((org, signal) => fleetApi.vehicles.list(org, "", signal));
  const [editing, setEditing] = useState<FleetVehicle | "new" | null>(null);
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
        title={t("fleet.nav.vehicles")}
        subtitle={t("vehicles.subtitle")}
        actions={
          manage && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              {t("vehicles.add")}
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
          title={t("vehicles.emptyTitle")}
          body={t("vehicles.emptyBody")}
          action={
            manage && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t("vehicles.add")}
              </Button>
            )
          }
        />
      )}
      {data && data.length > 0 && (
        <Table
          head={[
            t("vehicles.fields.name"),
            t("vehicles.fields.registration"),
            t("vehicles.fields.kind"),
            t("vehicles.size"),
            t("common.status"),
            "",
          ]}
        >
          {data.map((v) => (
            <tr key={v.id} className={v.is_active ? "" : "text-muted"}>
              <td className="px-4 py-3 font-medium">{v.name}</td>
              <td className="px-4 py-3 font-mono text-[13px]">
                <bdi dir="ltr">{v.registration}</bdi>
              </td>
              <td className="px-4 py-3">{t(`vehicles.kinds.${v.kind}`)}</td>
              <td className="px-4 py-3 tabular-nums">
                <bdi>
                  {tonnes(v.gross_weight_t)}
                  {v.height_m != null && ` · ${num(v.height_m, 1)} m`}
                  {v.axle_count != null && ` · ${t("vehicles.axles", { n: v.axle_count })}`}
                </bdi>
                {v.hazmat && (
                  <span className="ms-2">
                    <Badge tone="amber">{t("vehicles.hazmat")}</Badge>
                  </span>
                )}
              </td>
              <td className="px-4 py-3">
                <Badge tone={v.is_active ? "green" : "neutral"}>
                  {v.is_active ? t("common.active") : t("common.archived")}
                </Badge>
              </td>
              <td className="px-4 py-3 text-end">
                {manage && (
                  <div className="flex justify-end gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(v)}>
                      {t("common.edit")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => act(() => fleetApi.vehicles.update(orgId, v.id, { is_active: !v.is_active }))}
                    >
                      {v.is_active ? t("common.archive") : t("common.restore")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-danger"
                      onClick={() =>
                        window.confirm(t("vehicles.confirmDelete", { name: v.name })) &&
                        act(() => fleetApi.vehicles.remove(orgId, v.id))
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
        <VehicleEditor
          key={editing === "new" ? "new" : editing.id}
          vehicle={editing === "new" ? null : editing}
          open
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
