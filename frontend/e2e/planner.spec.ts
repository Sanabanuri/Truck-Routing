import { expect, test } from "@playwright/test";

const TRIP = "/?from=31.52040,74.35870,Lahore&to=33.68440,73.04790,Islamabad&t=25&every=25&rest=1";

test("plans a trip from a shared link and recommends a route", async ({ page }) => {
  await page.goto(TRIP);
  await expect(page.getByText("Recommended", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^[A-C] / }).first()).toBeVisible();
  await expect(page.getByText(/^Advisory only\./)).toBeVisible();
});

test("switches to Urdu and lays the page out right to left", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("combobox").filter({ hasText: "English" }).selectOption("ur");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.locator("html")).toHaveAttribute("lang", "ur");
});

test("help articles can be searched", async ({ page }) => {
  await page.goto("/help");
  const articles = page.locator("article");
  await expect(articles.first()).toBeVisible();
  const all = await articles.count();
  await page.getByLabel("Search help").fill("border");
  await expect.poll(() => articles.count()).toBeLessThan(all);
});
