import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { route } from "../test/fixtures";
import { RouteCard } from "./RouteCard";

const card = (r = route()) =>
  render(<RouteCard route={r} rank={1} recommended selected={false} onSelect={vi.fn()} onHover={vi.fn()} />);

describe("RouteCard", () => {
  it("shows how sure the forecast is", () => {
    card(route({}, { confidence: "low" }));
    expect(screen.getByText(i18n.t("confidence.route.low"))).toBeInTheDocument();
  });

  it("says nothing about confidence without a second model", () => {
    card(route({}, { confidence: null }));
    expect(screen.queryByText(/^Forecast:/)).not.toBeInTheDocument();
  });

  it("explains a border wait that is already in the arrival time", () => {
    card(
      route(
        {},
        {
          borders: [
            {
              id: "1",
              name: "Torkham",
              km: 210,
              at: "2026-12-25T01:00:00Z",
              tz: "Asia/Karachi",
              wait_min: 180,
              busy: true,
              usual_min: 60,
              note: "",
            },
          ],
          border_wait_min: 180,
        },
      ),
    );
    expect(screen.getByText(/Torkham/)).toBeInTheDocument();
    expect(screen.getByText(i18n.t("borders.included"))).toBeInTheDocument();
  });

  it("warns when the route is not truck-aware", () => {
    card(route({ truck_aware: false }));
    expect(screen.getByText(i18n.t("route.carRouting"))).toBeInTheDocument();
  });
});
