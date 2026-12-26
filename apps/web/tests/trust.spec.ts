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
});
