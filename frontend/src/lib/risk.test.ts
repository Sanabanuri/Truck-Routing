import { describe, expect, it } from "vitest";
import i18n from "../i18n";
import { checkpoint } from "../test/fixtures";
import { reason } from "./risk";

const foggy = (visibility_m: number | null, code = 0) =>
  checkpoint({
    weather: { ...checkpoint().weather!, visibility_m, code },
    risk: { ...checkpoint().risk!, level: 1, key: "moderate", label: "Moderate", drivers: ["visibility"] },
  });

describe("reason", () => {
  it("names fog read from humidity instead of the model's clear-sky visibility", () => {
    expect(reason(foggy(24_140))).toBe(i18n.t("reasons.fog"));
  });

  it("gives the reading when the model reports the fog itself", () => {
    expect(reason(foggy(150))).toBe("Visibility 150 m");
  });

  it("describes the weather on a low-risk stretch", () => {
    expect(reason(checkpoint())).toBe(i18n.t("wx.0"));
  });

  it("says when the forecast does not reach the checkpoint", () => {
    expect(reason(checkpoint({ weather: null, risk: null }))).toBe(i18n.t("reasons.beyond"));
  });
});
