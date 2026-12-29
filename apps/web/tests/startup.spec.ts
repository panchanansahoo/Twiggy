import { createServer } from "node:http";
import { expect, test } from "@playwright/test";
import { NextRequest } from "next/server";
import { GET } from "../src/app/api/[...path]/route";

test("anonymous session waits for a healthy database using only GET /ready", async () => {
  const calls: string[] = [];
  const server = createServer((request, response) => {
    calls.push(request.method + " " + request.url);
    if (calls.length === 1) return response.end("<html>Starting</html>");
    response.setHeader("Content-Type", "application/json");
    response.end(JSON.stringify({ status: "ready", database: calls.length === 2 ? "unavailable" : "ok" }));
  });
  const previous = process.env.TWIGGY_INTERNAL_URL;
  try {
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("No loopback port");
    process.env.TWIGGY_INTERNAL_URL = "http://127.0.0.1:" + address.port;
    for (const expected of [503, 503, 200]) {
      const request = new NextRequest("http://localhost/api/session?ignored=1", {
        headers: { "X-Twiggy": "web" },
      });
      const response = await GET(request, { params: Promise.resolve({ path: ["session"] }) });
      expect(response.status).toBe(expected);
      expect(await response.json()).toEqual(
        expected === 200 ? null : { error: { code: "BACKEND_STARTING" } },
      );
      expect(response.headers.has("set-cookie")).toBe(false);
    }
    expect(calls).toEqual(["GET /ready", "GET /ready", "GET /ready"]);
  } finally {
    if (previous === undefined) delete process.env.TWIGGY_INTERNAL_URL;
    else process.env.TWIGGY_INTERNAL_URL = previous;
    server.close();
  }
});

test("Genie waits out gateway failures before creating one guest", async ({ page }) => {
  let reads = 0;
  let guests = 0;
  await page.route("**/api/session", (route) => {
    reads++;
    if (reads === 1)
      return route.fulfill({ status: 504, contentType: "text/html", body: "Timeout" });
    if (reads === 2)
      return route.fulfill({ status: 503, json: { error: { code: "BACKEND_STARTING" } } });
    return route.continue();
  });
  await page.route("**/api/guest", (route) => {
    guests++;
    expect(reads).toBeGreaterThanOrEqual(3);
    return route.continue();
  });
  await page.goto("/genie");
  await expect(page.getByLabel("Message Genie")).toBeEnabled({ timeout: 12000 });
  await expect(page.getByText(/reach Twiggy/)).toHaveCount(0);
  expect(guests).toBe(1);
});

test("a lost guest response is never automatically replayed", async ({ page }) => {
  let guests = 0;
  let reads = 0;
  await page.route("**/api/session", (route) => {
    reads++;
    return route.continue();
  });
  await page.route("**/api/guest", async (route) => {
    guests++;
    // The server has set the cookie, but the response body was lost.
    await route.fetch();
    return route.fulfill({ status: 502, contentType: "text/html", body: "Bad gateway" });
  });
  await page.goto("/");
  await expect(page.getByText(/Waking up Twiggy/)).toBeVisible();
  await page.evaluate(() => {
    window.dispatchEvent(new Event("focus"));
    window.dispatchEvent(new Event("online"));
  });
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.locator(".venue").first()).toBeVisible();
  expect(reads).toBeGreaterThanOrEqual(2);
  expect(guests).toBe(1);
});

test("startup stops after bounded read retries without issuing a guest POST", async ({ page }) => {
  let reads = 0;
  let guests = 0;
  await page.clock.install();
  await page.route("**/api/session", (route) => {
    reads++;
    return route.fulfill({ status: 503, contentType: "text/html", body: "Starting" });
  });
  await page.route("**/api/guest", (route) => {
    guests++;
    return route.abort();
  });
  await page.goto("/genie");
  for (let attempt = 1; attempt <= 8; attempt++) {
    await expect.poll(() => reads).toBe(attempt);
    await page.clock.fastForward(15_000);
  }
  await expect(page.getByText(/Waking up Twiggy/)).toBeVisible();
  expect(reads).toBe(9);
  expect(guests).toBe(0);
});

test("wake-up notice appears only on BACKEND_STARTING and stays lighter when slow", async ({ page }) => {
  await page.clock.install();
  let mode: "slow" | "starting" = "slow";
  let release!: () => void;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/session", async (route) => {
    if (mode === "slow") {
      await hold;
      return route.fulfill({ status: 200, json: null });
    }
    return route.fulfill({ status: 503, json: { error: { code: "BACKEND_STARTING" } } });
  });
  await page.route("**/api/guest", (route) => route.abort());
  try {
    await page.goto("/login");
    await page.clock.fastForward(4_100);
    await expect(page.getByRole("status")).toContainText("Connecting to Twiggy…");
    await expect(page.getByText(/take about a minute/)).toHaveCount(0);
    release();
    mode = "starting";
    await page.goto("/login");
    await expect(page.getByRole("status")).toContainText(
      "Waking up Twiggy’s server. The first visit can take about a minute.",
    );
  } finally {
    release();
  }
});
