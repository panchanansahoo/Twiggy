import {
  test,
  expect,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { setupSpeech, words } from "../tests/speech";
import { randomUUID } from "node:crypto";
import type { Cart, Dish, Venue } from "../src/lib/shop";

const headers = { "X-Twiggy": "web" };
async function get<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get("/api/" + path, { headers });
  expect(response.ok(), path).toBe(true);
  return response.json();
}
async function guest(
  request: APIRequestContext,
  diet = "nonveg",
  allergens: string[] = [],
) {
  const response = await request.post("/api/guest", {
    headers,
    data: { city: "Bengaluru", diet, allergens },
  });
  expect(response.ok()).toBe(true);
}
async function catalog(request: APIRequestContext) {
  await guest(request);
  const { restaurants } = await get<{ restaurants: Venue[] }>(
    request,
    "restaurants?open_now=true&page_size=50",
  );
  const dishes = restaurants.flatMap((r) => r.matching_dishes);
  expect(dishes.length).toBeGreaterThan(0);
  return dishes;
}
const cart = (page: Page) => get<Cart>(page.request, "cart");
const last = (page: Page) => page.locator(".response").last();
const confirm = (page: Page) =>
  page.getByRole("button", { name: /Confirm order/ });
const active = (page: Page) => page.locator(".chat-cart .line-item");
async function open(page: Page) {
  await page.goto("/genie");
  await expect(page.getByLabel("Message Genie")).toBeVisible();
}
async function turn(page: Page, action: () => Promise<unknown>) {
  const pending = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/chat/stream") && r.request().method() === "POST",
  );
  await action();
  const res = await pending;
  expect(res.status()).toBe(200);
  expect(res.headers()["content-type"]).toContain("text/event-stream");
  const body = await res.text();
  expect(
    /confirmation_id|challenge_id|Authorization|Bearer |system_prompt|api_key|idempotency_key/i.test(
      body,
    ),
  ).toBe(false);
  expect(body.includes("event: message_end")).toBe(true);
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  return body;
}
async function ask(page: Page, message: string) {
  await page.getByLabel("Message Genie").fill(message);
  return turn(page, () => page.getByLabel("Send message").click());
}
async function add(page: Page, dish: Dish, count = 1) {
  const result = await ask(page, "Add " + count + " " + dish.id);
  expect(result).toContain("event: cart_updated");
  await expect(active(page)).toContainText(dish.name);
}
async function preview(page: Page) {
  const response = await ask(page, "Place the order");
  expect(response).toContain("event: order_preview");
  expect(response).toContain("event: confirmation_required");
  await expect(confirm(page)).toBeEnabled();
}
async function place(page: Page) {
  const result = await turn(page, () => confirm(page).click());
  expect(result).toContain("event: order_placed");
  await expect(active(page)).toHaveCount(0);
  await expect(page.getByLabel("Current delivery")).toBeVisible();
}
async function start(page: Page, request: APIRequestContext) {
  const dishes = await catalog(request);
  await open(page);
  await add(page, dishes[0]);
  await preview(page);
}
test("a milder swap preserves the quantity and waits for a selection", async ({ page }) => {
  await guest(page.request);
  await open(page);
  await ask(page, "add 2 D0001 under ₹700 without peanuts");
  await ask(page, "swap the dosa for something less spicy");
  const choices = last(page).getByRole("button", { name: /^Swap for / });
  await expect(choices.first()).toBeEnabled();
  const before = await cart(page);
  expect(before.items[0].dish_id).toBe("D0001");
  await turn(page, () => choices.first().click());
  const after = await cart(page);
  expect(after.items).toHaveLength(1);
  expect(after.items[0].dish_id).not.toBe("D0001");
  expect(after.items[0].quantity).toBe(2);
  expect(after.total_paise).toBeLessThan(70000);
  await preview(page);
});

test("signup, onboarding and a typed decision place exactly one order", async ({
  page,
  request,
}) => {
  const dish = (await catalog(request)).find((d) => d.veg_type === "veg")!;
  await page.goto("/signup");
  await page.locator("[name=name]").fill("Browser Customer");
  await page
    .locator("[name=email]")
    .fill("journey-" + randomUUID() + "@example.com");
  await page.locator("[name=password]").fill(randomUUID());
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByText("Continue to addresses").click();
  await page.getByRole("button", { name: "Add address" }).click();
  await page.locator("[name=address_line]").fill("Test apartment");
  await page.getByLabel("Latitude").fill("12.97");
  await page.getByLabel("Longitude").fill("77.59");
  await page.getByText("Save address").click();
  await expect(page.locator(".address")).toContainText("Test apartment");
  await open(page);
  await add(page, dish);
  await preview(page);
  await expect(page.locator(".decision")).toContainText("Test apartment");
  const placed = await ask(page, "I confirm");
  expect(placed).toContain("event: order_placed");
  await expect(page.getByLabel("Current delivery")).toBeVisible();
  await expect(active(page)).toHaveCount(0);
  expect((await get<{ total: number }>(page.request, "orders")).total).toBe(1);
});

test("search and menu flow updates an item and synchronizes a second tab", async ({
  page,
  context,
}) => {
  await open(page);
  const tab = await context.newPage();
  await tab.goto("/cart");
  await expect(tab.getByText("Nothing in your cart yet")).toBeVisible();
  const search = await ask(page, "Search restaurants");
  expect(search).toContain("event: restaurant_results");
  expect(search).toContain("event: dish_results");
  await expect(last(page)).toContainText("Searching restaurants");
  const href = await page
    .locator(".restaurant-link")
    .first()
    .getAttribute("href");
  await ask(page, "Show menu " + href!.split("/").pop());
  await expect(last(page)).toContainText("Checking menu");
  await turn(page, () =>
    last(page).locator(".dish-row button").first().click(),
  );
  await expect(tab.locator(".line-item")).toBeVisible();
  await ask(page, "Make it two");
  await expect(tab.locator(".stepper")).toHaveText("2");
  await expect(active(page).locator(".stepper")).toHaveText("2");
  expect((await cart(page)).items[0].quantity).toBe(2);
  await tab.close();
});

for (const constraint of ["allergen", "Jain", "budget"] as const) {
  test(
    constraint + " conflict is denied in Commerce without adding a dish",
    async ({ page, request }) => {
      const dishes = await catalog(request);
      const dish = dishes.find((d) =>
        constraint === "allergen" ? d.allergens?.length : !d.jain_friendly,
      )!;
      await guest(
        page.request,
        constraint === "Jain" ? "jain" : "nonveg",
        constraint === "allergen" ? [dish.allergens![0]] : [],
      );
      await open(page);
      const body = await ask(
        page,
        "Add " + dish.id + (constraint === "budget" ? " under ₹10" : ""),
      );
      expect(body).toContain("event: tool_failed");
      const code = {
        Jain: "DIET_VIOLATION",
        allergen: "ALLERGEN_CONFLICT",
        budget: "BUDGET_EXCEEDED",
      }[constraint];
      expect(body).toContain(code);
      await expect(last(page).locator(".activity")).toContainText(
        code.replaceAll("_", " "),
      );
      expect((await cart(page)).items).toHaveLength(0);
    },
  );
}

test("a high-value order needs a distinct second prompt after refresh", async ({
  page,
  request,
}) => {
  const dish = (await catalog(request))[0];
  await open(page);
  await add(page, dish, Number(200000n / BigInt(dish.price_paise) + 1n));
  await preview(page);
  const first = await turn(page, () => confirm(page).click());
  expect(first).toContain("event: additional_confirmation_required");
  expect(first).not.toContain("event: order_placed");
  expect((await get<{ total: number }>(page.request, "orders")).total).toBe(0);
  await page.reload();
  const second = page.getByRole("button", { name: /Confirm again/ });
  await expect(second).toBeEnabled();
  const placed = await turn(page, () => second.click());
  expect(placed).toContain("event: order_placed");
  expect((await get<{ total: number }>(page.request, "orders")).total).toBe(1);
});

test("live delivery survives reconnect and refresh without duplicate transitions", async ({
  page,
  request,
  context,
}) => {
  await start(page, request);
  await place(page);
  const timeline = page.getByLabel("Current delivery");
  await expect(timeline).toContainText("Live updates");
  await expect(timeline.locator("[aria-current=step]")).toContainText(
    "Accepted",
  );
  await context.setOffline(true);
  await expect(page.locator(".offline")).toBeVisible();
  await context.setOffline(false);
  await page.reload();
  await expect(timeline).toContainText("Live updates");
  await expect(timeline.locator("[aria-current=step]")).toContainText(
    "Delivered",
    { timeout: 30000 },
  );
  await expect(timeline.locator("time")).toHaveCount(5);
  await page.getByText("Track order →").click();
  await expect(page.getByRole("heading", { name: "Delivered" })).toBeVisible();
  await expect(page.locator("time")).toHaveCount(5);
});

test("tracking page follows cancellation through the same authenticated journal", async ({
  page,
  request,
  context,
}) => {
  await start(page, request);
  await place(page);
  const path = await page.getByText("Track order →").getAttribute("href");
  const other = await context.newPage();
  await other.goto(path!);
  await expect(other.getByText("Live updates")).toBeVisible();
  const tracked = await ask(page, "Track order");
  expect(tracked).toContain("event: order_status_changed");
  const cancelled = await ask(page, "Cancel order");
  expect(cancelled).toContain("CANCELLED");
  await expect(other.getByRole("heading", { name: "Cancelled" })).toBeVisible();
  await expect(
    page.getByLabel("Current delivery").locator("[aria-current=step]"),
  ).toContainText("Cancelled");
  await other.close();
});

test("refresh restores a review and a competing edit invalidates it", async ({
  page,
  request,
  context,
}) => {
  await start(page, request);
  await page.reload();
  await expect(confirm(page)).toBeEnabled();
  const tab = await context.newPage();
  await tab.goto("/cart");
  await tab.getByRole("button", { name: /Increase/ }).click();
  await expect(page.getByText("Review again")).toBeVisible();
  await expect(confirm(page)).toHaveCount(0);
  const conflict = await ask(page, "Make it three");
  expect(conflict).toContain("CART_VERSION_CONFLICT");
  expect((await cart(page)).items[0].quantity).toBe(2);
  await preview(page);
  await turn(page, () =>
    page
      .locator(".decision")
      .last()
      .getByText("Cancel", { exact: true })
      .click(),
  );
  expect((await get<{ total: number }>(page.request, "orders")).total).toBe(0);
  await tab.close();
});

test("two browser owners cannot share a chat, cart, order or event subscription", async ({
  page,
  request,
  browser,
  baseURL,
}) => {
  await start(page, request);
  const other = await browser.newPage({ baseURL });
  await open(other);
  const threads = await get<{ conversation_id: string }[]>(
    page.request,
    "conversations",
  );
  expect((await cart(other)).items).toHaveLength(0);
  expect(await get<unknown[]>(other.request, "conversations")).toHaveLength(0);
  const denial = await other.request.post("/api/chat/stream", {
    headers,
    data: { message: "yes", conversation_id: threads[0].conversation_id },
  });
  expect(denial.status()).toBe(404);
  await place(page);
  const url = await page.getByText("Track order →").getAttribute("href");
  expect(
    (
      await other.request.get("/api" + url + "/events", {
        headers,
        timeout: 5000,
      })
    ).status(),
  ).toBe(404);
  expect((await get<{ total: number }>(other.request, "orders")).total).toBe(0);
  await other.close();
});

test("a delivered meal can be revalidated, added without paying and forgotten", async ({
  page,
  request,
}) => {
  await start(page, request);
  await place(page);
  await expect(
    page.getByLabel("Current delivery").locator("[aria-current=step]"),
  ).toContainText("Delivered", { timeout: 30000 });
  const suggestion = await ask(page, "Order my usual");
  expect(suggestion).toContain("get_usual_order");
  expect(suggestion).not.toContain("offer_id");
  expect((await cart(page)).items.length).toBe(0);
  const result = await turn(page, () =>
    page.getByRole("button", { name: "Add meal to cart" }).click(),
  );
  expect(result).toContain("event: cart_updated");
  expect(result).not.toContain("event: order_placed");
  expect((await cart(page)).items.length).toBe(1);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/profile");
  await expect(page.getByText(/1 delivered/)).toBeVisible();
  await page.getByLabel("Preferred spice level").selectOption("0");
  await page.getByRole("button", { name: "Save meal choices" }).click();
  await expect(page.getByText("Choices saved")).toBeVisible();
  await page.getByRole("button", { name: "Clear learned preferences" }).click();
  await page
    .getByRole("button", { name: "Clear preferences", exact: true })
    .click();
  await expect(page.getByText("Learned preferences cleared")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Preferred spice level")).toHaveValue("0");
  await expect(page.getByText(/After your first delivery/)).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  expect((await get<{ total: number }>(page.request, "orders")).total).toBe(1);
});

test("a spoken yes cannot approve a displayed preview", async ({
  page,
  request,
}) => {
  await setupSpeech(page);
  await start(page, request);
  await page.getByLabel("Start voice input").click();
  await words(page, "Yes");
  await page.getByLabel("Stop recording").click();
  await expect(page.getByLabel("Message Genie")).toHaveValue("Yes");
  await expect(confirm(page)).toBeEnabled();
  const sent = page.waitForRequest("**/chat/stream");
  const result = await turn(page, () =>
    page.getByLabel("Send message").click(),
  );
  const body = (await sent).postDataJSON();
  expect(body.input_mode).toBe("voice");
  expect(body.reply_to).toBeUndefined();
  expect(result).toContain("event: clarification_required");
  expect(result).not.toContain("event: order_placed");
  expect((await get<{ total: number }>(page.request, "orders")).total).toBe(0);
  await preview(page);
  await place(page);
});
