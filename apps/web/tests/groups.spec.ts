import { expect, test } from "@playwright/test";

const headers = { "X-Twiggy": "web" };

test("group orders UI supports creation, invite link, and safe join landing", async ({
  page,
}) => {
  await page.goto("/groups");
  await expect(page.getByRole("heading", { name: "Group orders", exact: true })).toBeVisible({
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
  expect(link).toContain("/groups/join#token=");

  // Verify safe join landing page strips the token from the URL and never auto-consumes.
  await page.goto(link!);
  await expect(page.getByRole("heading", { name: /Join group order/i })).toBeVisible();
  expect(page.url()).not.toContain("token=");
  await expect(page.getByRole("button", { name: /Accept invitation/i })).toBeVisible();
});

test("group proxy route enforces auth and blocks unknown paths", async ({
  request,
}) => {
  expect((await request.get("/api/groups", { headers })).status()).toBe(401);
  expect((await request.get("/api/groups/not-a-uuid", { headers })).status()).toBe(404);
});

test("two isolated users sync via SSE on join and edit rules works", async ({
  browser,
}) => {
  const hostContext = await browser.newContext();
  const participantContext = await browser.newContext();
  const hostPage = await hostContext.newPage();
  const participantPage = await participantContext.newPage();

  try {
    await hostPage.goto("/groups");
    await expect(hostPage.getByRole("heading", { name: "Group orders", exact: true })).toBeVisible({
      timeout: 30000,
    });
    await hostPage.getByLabel("Group name").fill("Multi Context Lunch");
    await hostPage.getByRole("button", { name: "Create group cart" }).click();
    await expect(hostPage).toHaveURL(/\/groups\/[0-9a-f-]{36}$/);

    // Edit rules panel updates title via PATCH /api/groups/{id}
    await hostPage.getByRole("button", { name: "Edit rules" }).click();
    await hostPage.locator("#edit-group-title").fill("Edited Team Lunch");
    await hostPage.getByRole("button", { name: "Save rules" }).click();
    await expect(hostPage.getByRole("heading", { name: /Edited Team Lunch/i })).toBeVisible();

    // Host issues invite link
    await hostPage.getByRole("button", { name: "Create link" }).click();
    const link = await hostPage.locator("p.font-mono").textContent();
    expect(link).toContain("/groups/join#token=");

    // Second isolated browser joins via invite link
    await participantPage.goto(link!);
    await expect(participantPage.getByRole("heading", { name: /Join group order/i })).toBeVisible();
    await participantPage.getByRole("button", { name: /Accept invitation/i }).click();
    await expect(participantPage).toHaveURL(/\/groups\/[0-9a-f-]{36}$/);
    await expect(participantPage.getByRole("heading", { name: /Edited Team Lunch/i })).toBeVisible();

    // Participant cannot see host-only controls
    await expect(participantPage.getByRole("button", { name: "Lock cart" })).toHaveCount(0);
    await expect(participantPage.getByRole("button", { name: "Close group" })).toHaveCount(0);
    await expect(participantPage.getByText("Invite participants")).toHaveCount(0);

    // Host sees participant appear via live SSE without manual reload
    await expect(hostPage.getByText("participant", { exact: true }).first()).toBeVisible({
      timeout: 15000,
    });
  } finally {
    await hostContext.close();
    await participantContext.close();
  }
});
