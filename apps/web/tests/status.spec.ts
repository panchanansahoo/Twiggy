import { expect, test } from "@playwright/test";

for (const width of [1280, 375]) {
  test(`shows live services at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const backend = page.waitForResponse("**/health");
    const db = page.waitForResponse("**/ready");
    await page.goto("/status");
    expect((await backend).status()).toBe(200);
    expect((await db).status()).toBe(200);
    await expect(page.getByRole("heading", { name: "API & database operational" })).toBeVisible();
    await expect(page.getByText("Connected", { exact: true })).toHaveCount(2);
    await expect(page.getByRole("link", { name: "API docs" })).toHaveAttribute("href", /\/docs$/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: info.outputPath("status.png"), fullPage: true });
    expect(errors).toEqual([]);
  });
}

test("distinguishes an unavailable database from an unreachable API and retries", async ({ page }) => {
  await page.route("**/ready", route => route.fulfill({
    status: 503,
    json: { status: "not_ready", database: "unavailable" },
  }));
  await page.goto("/status");
  await expect(page.getByRole("heading", {name: "Database unavailable"})).toBeVisible();
  await expect(page.getByText("Connected", { exact: true })).toHaveCount(1);
  await page.unroute("**/ready");
  await page.route("**/ready", route => route.abort());
  await page.route("**/health", route => route.abort());
  const retry = page.getByRole("button", { name: "Check again" });
  await retry.click();
  await expect(page.getByRole("heading", {name: "API unreachable"})).toBeVisible();
  await expect(page.getByText("Unknown", { exact: true })).toBeVisible();
  await page.unrouteAll();
  await retry.click();
  await expect(page.getByRole("heading", {name: "API & database operational"})).toBeVisible();
});

test("shows waking up state on transient 502 gateway startup responses", async ({ page }) => {
  await page.route("**/health", (route) =>
    route.fulfill({ status: 502, body: "<html>Starting</html>", contentType: "text/html" }),
  );
  await page.route("**/ready", (route) =>
    route.fulfill({ status: 502, body: "<html>Starting</html>", contentType: "text/html" }),
  );
  await page.goto("/status");
  await expect(page.getByRole("heading", { name: "Server waking up" })).toBeVisible();
  await expect(page.getByText("Waking up", { exact: true })).toHaveCount(2);
});
