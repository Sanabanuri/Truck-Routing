import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { RouteStopsState } from "../lib/stops";
import { StopsSummary } from "./RouteStops";

const state = (over: Partial<RouteStopsState> = {}): RouteStopsState => ({
  data: {
    stops: [
      { kind: "fuel", name: "PSO", lat: 31.6, lon: 74.2, km: 12, truck_ok: true, off_road_km: 0.1 },
      { kind: "rest_area", name: "Bhera Services", lat: 32.4, lon: 72.9, km: 180, truck_ok: null, off_road_km: 0.2 },
      { kind: "weighbridge", name: "", lat: 32.5, lon: 72.9, km: 190, truck_ok: null, off_road_km: 0 },
    ],
    counts: { fuel: 1, rest_area: 1, weighbridge: 1 },
    longest_without_fuel_km: 168,
    complete: true,
    route_km: 375,
  },
  loading: false,
  failed: false,
  retry: vi.fn(),
  ...over,
});

describe("StopsSummary", () => {
  it("counts the stops, flags a long stretch without fuel and lists rest areas on demand", async () => {
    render(<StopsSummary stops={state()} />);
    expect(screen.getByText(/168/)).toBeInTheDocument();
    expect(screen.queryByText("Bhera Services")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText("Bhera Services")).toBeInTheDocument();
  });

  it("doesn't claim a fuel gap when the list was capped", () => {
    const capped = state();
    render(<StopsSummary stops={{ ...capped, data: { ...capped.data!, longest_without_fuel_km: null, complete: false } }} />);
    expect(screen.queryByText(/168/)).not.toBeInTheDocument();
    expect(screen.getByText(/not every station/)).toBeInTheDocument();
  });

  it("offers a retry when the lookup fails", async () => {
    const retry = vi.fn();
    render(<StopsSummary stops={state({ data: null, failed: true, retry })} />);
    await userEvent.click(screen.getByRole("button"));
    expect(retry).toHaveBeenCalledOnce();
  });
});
