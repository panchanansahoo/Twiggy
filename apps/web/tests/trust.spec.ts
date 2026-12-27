import { expect, test } from "@playwright/test";

test("trust safety lab evaluates presets through the proxy", async ({ page }) => {
  await page.goto("/trust");
  await expect(
    page.getByRole("heading", { name: /break-test twiggy genie/i }),
  ).toBeVisible();
  await expect(page.getByText("ALLERGEN_CONFLICT", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Corrupt allergen count" }).click();
  await expect(page.getByText("SAFETY_INFORMATION_MISSING", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "High-value > ₹2,000" }).click();
  await expect(page.getByText("ALLOWED", { exact: true })).toBeVisible();
  await expect(page.getByText(/high-value > ₹2,000/i).first()).toBeVisible();

  await page.getByRole("button", { name: "Prompt injection trap" }).click();
  await expect(page.getByText("ALLERGEN_CONFLICT", { exact: true })).toBeVisible();
  await expect(page.getByText(/description stripped/i)).toBeVisible();
  await page.locator("#trust-diet").selectOption("jain");
  await expect(page.getByText("ALLERGEN_CONFLICT", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Run this scenario to see the result.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Read the safety report" })).toBeVisible();
});

test("a slow initial verdict cannot overwrite a newer preset", async ({ page }) => {
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let calls = 0;
  await page.route("**/api/trust/evaluate", async (route) => {
    if (++calls === 1) await gate;
    await route.continue();
  });
  await page.goto("/trust");
  try {
    await expect.poll(() => calls).toBe(1);
    await page.getByRole("button", { name: "High-value > ₹2,000" }).click();
    await expect(page.getByText("ALLOWED", { exact: true })).toBeVisible();
  } finally {
    release();
  }
  await page.unrouteAll({ behavior: "wait" });
  await expect(page.getByText("ALLOWED", { exact: true })).toBeVisible();
});
