/** "Save to fleet" from the planner: the planned trip becomes a fleet trip. Loaded on demand. */
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Modal, Notice } from "../../components/kit";
import { Spinner } from "../../components/ui";
import { type Driver, type FleetVehicle, fleetApi } from "../../lib/fleet";
import { useSession } from "../../lib/useSession";
import type { PlanRequest } from "../../types";
import { toPlace } from "./route";
import { TripEditor } from "./TripsPage";

export default function SaveTripDialog({
  request,
  vehicleId,
  onClose,
  onSaved,
}: {
  request: PlanRequest;
  vehicleId: string | null;
  onClose: () => void;
  onSaved: (planned: boolean) => void;
}) {
  const { t } = useTranslation();
  const { active, can } = useSession();
  const orgId = active?.organization.id;
  const [lists, setLists] = useState<{ vehicles: FleetVehicle[]; drivers: Driver[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!orgId) return;
    const ctrl = new AbortController();
    Promise.all([
      fleetApi.vehicles.list(orgId, "", ctrl.signal),
      can("drivers.view") ? fleetApi.drivers.list(orgId, "", ctrl.signal) : Promise.resolve([] as Driver[]),
    ]).then(
      ([vehicles, drivers]) => setLists({ vehicles, drivers }),
      (e: Error) => e.name !== "AbortError" && setError(e.message),
    );
    return () => ctrl.abort();
  }, [orgId, can]);

  if (!lists) {
    return (
      <Modal open title={t("trips.add")} onClose={onClose}>
        {error ? <Notice tone="error">{error}</Notice> : <Spinner />}
      </Modal>
    );
  }
  return (
    <TripEditor
      trip={null}
      draft={{
        route: {
          origin: toPlace(request.origin),
          destination: toPlace(request.destination),
          region: request.region ?? active?.organization.region ?? "",
          interval_km: request.interval_km,
          rest_stops: request.rest_stops,
        },
        vehicle: vehicleId,
        departure: request.departure,
      }}
      vehicles={lists.vehicles}
      drivers={lists.drivers}
      onClose={onClose}
      onSaved={onSaved}
    />
  );
}
