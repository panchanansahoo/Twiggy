import { expect, test } from "@playwright/test";

const headers = { "X-Twiggy": "web" };

test("group orders UI supports creation, invite link, and safe join landing", async ({
  page,
}) => {
  await page.goto("/groups");
  await expect(page.getByRole("heading", { name: /Group orders/i })).toBeVisible({
    timeout: 30000,
  });
  await page.getByLabel("Group name").fill("UI Test Lunch");
  await page.getByRole("button", { name: "Create group cart" }).click();
  await expect(page).toHaveURL(/\/groups\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { name: /UI Test Lunch/i })).toBeVisible();
  await expect(page.getByText(/host/i).first()).toBeVisible();

  await page.getByRole("button", { name: "Create link" }).click();
  await expect(page.getByRole("button", { name: /Copy link/i })).toBeVisible();
  const link = await page.locator("p.font-mono").textContent();
  expect(link).toContain("/groups/join?token=");

  // Verify safe join landing page does not crash or auto-consume on load.
  await page.goto(link!);
  await expect(page.getByRole("heading", { name: /Join group order/i })).toBeVisible();
  await expect(page.getByRole("button", { name: /Accept invitation/i })).toBeVisible();
});

test("group proxy route enforces auth and blocks unknown paths", async ({
  request,
}) => {
  expect((await request.get("/api/groups", { headers })).status()).toBe(401);
  expect((await request.get("/api/groups/not-a-uuid", { headers })).status()).toBe(404);
});
