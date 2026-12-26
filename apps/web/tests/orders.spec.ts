import { expect, test, type Page } from "@playwright/test";

const id = "69cceb84-6b26-40a7-9616-62da0d54b78a";
const stages = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
function event(sequence: number, status = stages[sequence - 1]) {
  return {
    sequence,
    status,
    order_id: id,
    created_at: new Date(Date.UTC(2026, 1, 4, 7, sequence)).toISOString(),
  };
}
const order = {
  order_id: id,
  placed_at: event(1).created_at,
  total_paise: 42750,
  fees_paise: 750,
  restaurant: { name: "Fern & Pepper" },
  status: "PLACED",
  can_cancel: true,
  delivery_address: { address_line: "42 Market Street", city: "Hyderabad" },
  items: [
    {
      dish_id: "sample",
      name: "Vegetable thali",
      quantity: 2,
      line_total_paise: 42000,
    },
  ],
  history: [event(1)],
};
function frame(sequence: number) {
  return `id: ${sequence}\nevent: status\ndata: ${JSON.stringify(event(sequence))}\n\n`;
}

async function open(page: Page, empty = false) {
  await page.route("**/api/orders?**", (route) => {
    expect(route.request().headers().authorization).toBe(
      "Bearer test-tracking",
    );
    return route.fulfill({
      json: {
        orders: empty ? [] : [order],
        page: 1,
        page_size: 8,
        total: empty ? 0 : 1,
      },
    });
  });
  await page.route("**/api/orders/" + id, (route) =>
    route.fulfill({ json: order }),
  );
  await page.goto("/status");
  await page.getByRole("link", { name: "Orders", exact: true }).click();
  await page.getByRole("button", { name: "Use an access token" }).click();
  await page.getByLabel("Access token").fill("test-tracking");
  await page.getByLabel("Access token").press("Enter");
  if (empty) return;
  await page.getByRole("button", { name: /Fern & Pepper/ }).press("Enter");
}

for (const width of [320, 768, 1024, 1440]) {
  test(`shows the five statuses and resumes by sequence at ${width}px`, async ({
    page,
  }, info) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.setViewportSize({ width, height: 900 });
    const cursors: string[] = [];
    await page.route("**/api/orders/*/events", (route) => {
      const headers = route.request().headers();
      expect(headers.authorization).toBe("Bearer test-tracking");
      cursors.push(headers["last-event-id"]);
      return route.fulfill({
        contentType: "text/event-stream",
        body:
          cursors.length === 1
            ? "event: heartbeat\ndata: {}\n\n" + frame(2)
            : frame(2) + frame(3) + frame(3) + frame(4) + frame(5),
      });
    });
    await open(page);
    await expect(
      page.getByRole("heading", { name: "Accepted", exact: true }),
    ).toBeVisible();
    await expect(page.getByText("₹427.50")).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Cancel order" }),
    ).toBeEnabled();
    await expect(
      page.getByRole("heading", { name: "Delivered", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Cancel order" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("list", { name: "Delivery timeline" }).locator("time"),
    ).toHaveCount(5);
    expect(cursors).toEqual(["1", "2"]);
    expect(page.url()).toMatch(/\/orders$/);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await page.screenshot({
      path: info.outputPath("delivered.png"),
      fullPage: true,
    });
    expect(errors).toEqual([]);
  });
}

test("cancellation requires a decision and stops further progression", async ({
  page,
}) => {
  let calls = 0;
  await page.route("**/api/orders/*/events", (route) =>
    route.fulfill({
      contentType: "text/event-stream",
      body: "event: heartbeat\ndata: {}\n\n",
    }),
  );
  await page.route("**/api/orders/*/cancel", (route) => {
    calls++;
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers().authorization).toBe(
      "Bearer test-tracking",
    );
    return route.fulfill({
      json: {
        ...order,
        status: "CANCELLED",
        can_cancel: false,
        history: [event(1), event(2, "CANCELLED")],
      },
    });
  });
  await open(page);
  const cancel = page.getByRole("button", { name: "Cancel order" });
  await cancel.click();
  await page.getByRole("button", { name: "Keep order" }).click();
  expect(calls).toBe(0);
  await cancel.click();
  await page
    .getByRole("button", { name: "Confirm cancellation" })
    .press("Enter");
  await expect(page.getByRole("heading", { name: "Cancelled" })).toBeVisible();
  await expect(cancel).toHaveCount(0);
  await expect(page.getByText("Preparing")).toHaveCount(0);
  expect(calls).toBe(1);
});

test("empty orders and expired sessions have a recovery path", async ({
  page,
}) => {
  await open(page, true);
  await expect(
    page.getByRole("heading", { name: "No orders yet" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Switch account" }).click();
  await page.route("**/api/orders?**", (route) =>
    route.fulfill({ status: 401, json: {} }),
  );
  await page.getByRole("button", { name: "Use an access token" }).click();
  await page.getByLabel("Access token").fill("expired");
  await page.getByRole("button", { name: "View orders" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "session has ended",
  );
});
