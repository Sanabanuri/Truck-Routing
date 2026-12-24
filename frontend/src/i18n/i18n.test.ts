import { describe, expect, it } from "vitest";
import i18n, { directionOf } from ".";

describe("languages", () => {
  it("lays Urdu and Arabic out right to left", async () => {
    await i18n.changeLanguage("ur");
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ur");
    await i18n.changeLanguage("en");
    expect(document.documentElement.dir).toBe("ltr");
    expect(directionOf("ar")).toBe("rtl");
  });
});
