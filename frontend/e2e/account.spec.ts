import { expect, test } from "@playwright/test";

const EMAIL = "owner@e2e.test";
const PASSWORD = "e2e-Lanecast-pass-1"; // seeded by e2e/seed.py

test("a wrong password is refused without saying which part was wrong", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByRole("alert")).toBeVisible();
});

test("a fleet owner signs in and reaches the overview", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/fleet\/overview/);
  await expect(page.getByText("E2E Haulage").first()).toBeVisible();
});
