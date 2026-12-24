/** Places along the selected route (fuel, rest areas, weighbridges), fetched after the plan. */
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Route, RouteStopKind, RouteStops } from "../types";
import { api } from "./api";

export const STOP_COLORS: Record<RouteStopKind, string> = {
  fuel: "#6f7782",
  rest_area: "#2f7d5b",
  weighbridge: "#a4671b",
};

type State = { routeId: string; data: RouteStops | null; failed: boolean };

export function useRouteStops(route: Route | null) {
  const [state, setState] = useState<State | null>(null);
  const [attempt, setAttempt] = useState(0);
  const id = route?.id ?? null;
  const geometry = route?.geometry;
  useEffect(() => {
    if (!id || !geometry) return;
    const ctrl = new AbortController();
    api.stops(geometry, ctrl.signal).then(
      (data) => setState({ routeId: id, data, failed: false }),
      () => {
        if (!ctrl.signal.aborted) setState({ routeId: id, data: null, failed: true });
      },
    );
    return () => ctrl.abort();
  }, [id, geometry, attempt]);
  const current = state && state.routeId === id ? state : null;
  const retry = useCallback(() => {
    setState(null);
    setAttempt((n) => n + 1);
  }, []);
  return useMemo(
    () => ({ data: current?.data ?? null, loading: Boolean(id) && !current, failed: current?.failed ?? false, retry }),
    [current, id, retry],
  );
}

export type RouteStopsState = ReturnType<typeof useRouteStops>;
