import { type FormEvent, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Button,
  EmptyState,
  Modal,
  Notice,
  PageHeader,
  SelectField,
  SkeletonRows,
  TextField,
} from "../../components/kit";
import { ApiError } from "../../lib/api";
import { type Driver, type FleetVehicle, type Template, fleetApi } from "../../lib/fleet";
import { km, shortPlace } from "../../lib/format";
import { Link } from "../../lib/Link";
import { useSession } from "../../lib/useSession";
import { FleetLayout } from "./FleetLayout";
import { useOrgData } from "./useOrgData";
import { RouteFields } from "./routeFields";
import { type RouteState, plannerLink, toPlace, toPoint } from "./route";
import { TripEditor } from "./TripsPage";

function TemplateEditor({
  template,
  vehicles,
  onClose,
  onSaved,
}: {
  template: Template | null;
  vehicles: FleetVehicle[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const { active } = useSession();
  const orgId = active?.organization.id ?? "";
  const [name, setName] = useState(template?.name ?? "");
  const [vehicle, setVehicle] = useState(template?.vehicle ?? "");
  const [route, setRoute] = useState<RouteState>({
    origin: toPlace(template?.origin),
    destination: toPlace(template?.destination),
    region: template?.region ?? active?.organization.region ?? "",
    interval_km: template?.interval_km ?? 25,
    rest_stops: template?.rest_stops ?? true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!route.origin || !route.destination) {
      setError(new ApiError(t("form.pickBoth")));
      return;
    }
    setBusy(true);
    setError(null);
    const body = {
      name: name.trim(),
      vehicle: vehicle || null,
      origin: toPoint(route.origin),
      destination: toPoint(route.destination),
      region: route.region,
      interval_km: route.interval_km,
      rest_stops: route.rest_stops,
    };
    try {
      if (template) await fleetApi.templates.update(orgId, template.id, body);
      else await fleetApi.templates.create(orgId, body);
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
      wide
      onClose={onClose}
      title={template ? t("routes.edit") : t("routes.add")}
      footer={
        <>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="submit" form="template-form" variant="primary" busy={busy}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <form id="template-form" onSubmit={submit} className="grid gap-3.5 sm:grid-cols-2" noValidate>
        {error && Object.keys(error.fields).length === 0 && (
          <div className="sm:col-span-2">
            <Notice tone="error">{error.message}</Notice>
          </div>
        )}
        <TextField
          label={t("routes.name")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          placeholder={t("routes.namePlaceholder")}
          error={error?.fields.name}
          className="sm:col-span-2"
          autoFocus
        />
        <RouteFields value={route} onChange={setRoute} errors={error?.fields} />
        <SelectField
          label={t("routes.vehicle")}
          value={vehicle}
          onChange={(e) => setVehicle(e.target.value)}
          error={error?.fields.vehicle}
          className="sm:col-span-2"
        >
          <option value="">{t("routes.anyVehicle")}</option>
          {vehicles
            .filter((v) => v.is_active || v.id === template?.vehicle)
            .map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} · {v.registration}
              </option>
            ))}
        </SelectField>
      </form>
    </Modal>
  );
}

/** Straight-line distance, for a rough sense of each route's length before it's planned. */
function crowKm(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const r = Math.PI / 180;
  const h =
    Math.sin(((b.lat - a.lat) * r) / 2) ** 2 +
    Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(((b.lon - a.lon) * r) / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

export function RoutesPage() {
  const { t } = useTranslation();
  const { can } = useSession();
  const { data, error, reload, orgId } = useOrgData((org, signal) => fleetApi.templates.list(org, "", signal));
  const vehicles = useOrgData((org, signal) => fleetApi.vehicles.list(org, "", signal));
  const drivers = useOrgData((org, signal) =>
    can("drivers.view") ? fleetApi.drivers.list(org, "", signal) : Promise.resolve([] as Driver[]),
  );
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  const [scheduling, setScheduling] = useState<Template | null>(null);
  const [notice, setNotice] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const manage = can("trips.manage");
  const vehicleById = useMemo(() => new Map((vehicles.data ?? []).map((v) => [v.id, v])), [vehicles.data]);

  return (
    <FleetLayout>
      <PageHeader
        title={t("fleet.nav.routes")}
        subtitle={t("routes.subtitle")}
        actions={
          manage && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              {t("routes.add")}
            </Button>
          )
        }
      />
      {(error || notice) && (
        <div className="mb-4">
          <Notice tone={notice?.tone ?? "error"}>{error ?? notice?.text}</Notice>
        </div>
      )}
      {!data && !error && <SkeletonRows />}
      {data && data.length === 0 && (
        <EmptyState
          title={t("routes.emptyTitle")}
          body={t("routes.emptyBody")}
          action={
            manage && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t("routes.add")}
              </Button>
            )
          }
        />
      )}
      {data && data.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((tpl) => (
            <li key={tpl.id} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4 shadow-card">
              <div>
                <h2 className="font-display text-[17px] font-semibold">{tpl.name}</h2>
                <p className="mt-0.5 text-[13px] text-ink-2">
                  {shortPlace(tpl.origin.label)} <span className="inline-block rtl:-scale-x-100">→</span>{" "}
                  {shortPlace(tpl.destination.label)}
                </p>
                <p className="mt-1 text-[12px] text-muted">
                  {t("routes.crow", { d: km(Math.round(crowKm(tpl.origin, tpl.destination))) })}
                  {" · "}
                  {tpl.vehicle_name ?? t("routes.anyVehicle")}
                  {tpl.region && ` · ${t(`regions.${tpl.region}`)}`}
                </p>
              </div>
              <div className="mt-auto flex flex-wrap gap-1.5">
                <Link
                  to={plannerLink(tpl, tpl.vehicle ? vehicleById.get(tpl.vehicle) : null)}
                  className="inline-flex h-8 items-center rounded-lg bg-ink px-2.5 text-[13px] font-semibold text-on-ink hover:opacity-90"
                >
                  {t("routes.plan")}
                </Link>
                {manage && (
                  <>
                    <Button size="sm" onClick={() => setScheduling(tpl)} disabled={!vehicles.data}>
                      {t("routes.schedule")}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(tpl)}>
                      {t("common.edit")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-danger"
                      onClick={async () => {
                        if (!window.confirm(t("routes.confirmDelete", { name: tpl.name }))) return;
                        try {
                          await fleetApi.templates.remove(orgId, tpl.id);
                          reload();
                        } catch (e) {
                          setNotice({ tone: "error", text: (e as Error).message });
                        }
                      }}
                    >
                      {t("common.delete")}
                    </Button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {editing && vehicles.data && (
        <TemplateEditor
          key={editing === "new" ? "new" : editing.id}
          template={editing === "new" ? null : editing}
          vehicles={vehicles.data}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
      {scheduling && vehicles.data && (
        <TripEditor
          trip={null}
          draft={{
            route: {
              origin: toPlace(scheduling.origin),
              destination: toPlace(scheduling.destination),
              region: scheduling.region,
              interval_km: scheduling.interval_km,
              rest_stops: scheduling.rest_stops,
            },
            vehicle: scheduling.vehicle,
          }}
          vehicles={vehicles.data}
          drivers={drivers.data ?? []}
          onClose={() => setScheduling(null)}
          onSaved={(planned) => {
            setScheduling(null);
            setNotice({ tone: "success", text: planned ? t("trips.savedPlanned") : t("trips.saved") });
          }}
        />
      )}
    </FleetLayout>
  );
}
