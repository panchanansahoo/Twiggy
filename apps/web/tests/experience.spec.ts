import { test, expect, type Page, type TestInfo } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { randomUUID } from "node:crypto";

test.setTimeout(150_000);
test.beforeEach(({ page }) => page.setDefaultTimeout(20000));
const headers = { "X-Twiggy": "web" };
async function audit(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect
    .soft(
      violations.map((v) => [
        v.id,
        v.nodes[0].target,
        v.nodes[0].failureSummary,
      ]),
      page.url(),
    )
    .toEqual([]);
}
async function screens(page: Page, info: TestInfo, name: string) {
  for (const width of [360, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: width < 768 ? 844 : 950 });
    await page.evaluate(() =>
      Promise.all([
        document.fonts.ready,
        ...[...document.images]
          .filter((img) => !img.complete)
          .map(
            (img) =>
              new Promise((resolve) => {
                img.addEventListener("load", resolve, { once: true });
                img.addEventListener("error", resolve, { once: true });
              }),
          ),
      ]),
    );
    await page.screenshot({
      path: info.outputPath(name + "-" + width + ".png"),
    });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    if (width === 360 || width === 1440) await audit(page);
  }
}

test("live catalog, keyboard filters, menus and Genie fit the five breakpoints", async ({
  page,
}, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.locator(".venue").first()).toBeVisible({ timeout: 30000 });
  await screens(page, info, "home");
  await page.getByRole("button", { name: "Filters" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.locator(".venue .heart").first().click();
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByLabel("Saved on this device").check();
  await page.getByText("Apply filters").click();
  await expect(page.locator(".venue")).toHaveCount(1);
  await page.locator(".venue a").first().click();
  await expect(page.locator(".menu-head")).toBeVisible();
  await screens(page, info, "menu");
  await page
    .getByPlaceholder("Search this menu")
    .fill("unavailable-example-000");
  await expect(page.getByText(/No dishes match/)).toBeVisible();
  await page.locator(".desktop-nav").getByText("Ask Genie").click();
  await expect(page.locator(".suggestions button")).toHaveCount(6);
  await screens(page, info, "genie");
  await page.context().setOffline(true);
  await expect(page.getByText(/You’re offline/)).toBeVisible();
  await page.context().setOffline(false);
  await expect(page.getByText(/You’re offline/)).toHaveCount(0);
  expect(errors).toEqual([]);
});
test("real session proxy, chat stream and history stay scoped to the guest", async ({
  page,
  context,
}) => {
  expect((await page.request.get("/api/session")).status()).toBe(403);
  expect(
    (
      await page.request.post("/api/guest", {
        headers: { ...headers, Origin: "https://unrelated.example" },
      })
    ).status(),
  ).toBe(403);
  expect((await page.request.get("/api/cart", { headers })).status()).toBe(401);
  expect((await page.request.get("/api/auth/me", { headers })).status()).toBe(
    404,
  );
  await page.goto("/");
  await expect(page.locator(".venue").first()).toBeVisible();
  const session = (await context.cookies()).find(
    (c) => c.name === "twiggy_session",
  );
  expect(session?.httpOnly).toBe(true);
  expect(session?.sameSite).toBe("Strict");
  await page
    .getByLabel("Ask Genie", { exact: true })
    .fill("What is the total?");
  await page.getByLabel("Send to Genie").click();
  await expect(page.locator(".activity")).toContainText("Calculating total", {
    timeout: 60000,
  });
  await expect(page.locator(".response")).toContainText("Your cart is empty.");
  await page.getByText("New conversation").click();
  await page.locator(".recent button").first().click();
  await expect(page.locator(".user-line")).toHaveText("What is the total?");
  await expect(page.locator(".response")).toContainText("Your cart is empty.");
  await page.goto("/mcp-guide");
  await expect(page.getByText("Connect to Twiggy")).toBeVisible();
  const mcp = await page.getByLabel("MCP endpoint").innerText();
  expect(new URL(mcp).pathname).toBe("/mcp");
  await expect(page.getByLabel("Token endpoint")).toHaveText(
    "POST " + new URL(mcp).origin + "/api/eval/token",
  );
  await expect(page.getByText(/npx @modelcontextprotocol/)).toContainText(mcp);
  await audit(page);
  await context.clearCookies();
  await page.goto("/addresses");
  await expect(
    page.getByRole("heading", { name: "Sign in to continue" }),
  ).toBeVisible();
});

test("a slow guest connection shows progress and creates one owner", async ({ page }) => {
  let requests = 0;
  let resume!: () => void;
  const gate = new Promise<void>((resolve) => { resume = resolve; });
  await page.route("**/api/guest", async (route) => {
    requests++;
    await gate;
    await route.continue();
  });
  await page.goto("/");
  const progress = page.getByText(/Connecting to Twiggy/);
  try {
    await expect(progress).toBeVisible();
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  } finally {
    resume();
  }
  await expect(progress).toBeHidden({ timeout: 25000 });
  expect(requests).toBe(1);
});

test("signup, onboarding, address management, logout and login use the real API", async ({
  page,
}) => {
  const email = "web-" + randomUUID() + "@example.com",
    password = randomUUID();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/signup");
  await audit(page);
  await page.getByLabel("Name", { exact: true }).fill("Test Customer");
  await page.locator("[name=email]").fill(email);
  await page.locator("[name=password]").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(
    page.getByRole("heading", { name: "Make it yours" }),
  ).toBeVisible();
  await page.getByRole("combobox", { name: "Diet" }).selectOption("jain");
  await page.getByRole("checkbox", { name: /peanut/i }).check();
  await page.getByLabel(/Default budget/).fill("500");
  await page.getByText("Continue to addresses").click();
  await page.getByRole("button", { name: "Add address" }).click();
  await page.locator("[name=address_line]").fill("Test residence");
  await page.getByLabel("Latitude").fill("12.97");
  await page.getByLabel("Longitude").fill("77.59");
  await page.getByText("Save address").click();
  await expect(page.locator(".address")).toContainText("Test residence");
  await page.getByRole("button", { name: "Edit" }).click();
  await page.locator("[name=address_line]").fill("Test apartment");
  await page.getByText("Save address").click();
  await expect(page.locator(".address")).toContainText("Test apartment");
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Delete address" }).click();
  await expect(page.locator(".address")).toHaveCount(0);
  await page.locator(".bottom-nav").getByText("Profile").click();
  await expect(page.getByRole("checkbox", { name: /peanut/i })).toBeChecked();
  await expect(page.getByRole("combobox", { name: "Diet" })).toHaveValue(
    "jain",
  );
  await audit(page);
  const other = await page.context().newPage();
  await other.goto("/profile");
  await expect(other.getByText("Sign out")).toBeVisible();
  await page.getByText("Sign out").click();
  await page.waitForURL("**/login");
  await expect(
    other.getByRole("heading", { name: "Sign in to continue" }),
  ).toBeVisible();
  await other.close();
  await page.locator("[name=email]").fill(email);
  await page.locator("[name=password]").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL("/");
  await expect(page.locator(".bottom-nav")).toContainText("Profile");
});

for (const expired of [false, true]) {
  test(
    expired
      ? "expired chat reviews cannot trigger an approval"
      : "fixture stream binds both mobile approvals to different public messages",
    async ({ page }, info) => {
      await page.setViewportSize({ width: 360, height: 820 });
      const expires_at = new Date(
        Date.now() + (expired ? -10000 : 180000),
      ).toISOString();
      const item = {
        id: "line",
        dish_id: "test",
        name: "Test meal",
        quantity: 2,
        unit_price_paise: 100050,
        line_total_paise: 200100,
        allergens: ["soy"],
      };
      const cart = {
        cart_version: 4,
        items: [item],
        restaurant: { name: "Fixture cafe" },
        total_paise: 200100,
        subtotal_paise: 200100,
        fees_paise: 0,
        eta_minutes: 21,
        warnings: [],
        violations: [],
      };
      await page.route("**/api/session", (route) =>
        route.fulfill({
          json: { id: "fixture", city: "Pune", is_evaluation: true },
        }),
      );
      await page.route("**/api/cart", (route) => route.fulfill({ json: cart }));
      await page.route("**/api/conversations", (route) =>
        route.fulfill({ json: [] }),
      );
      await page.route("**/api/conversations/summaries*", (route) =>
        route.fulfill({ json: { summaries: [], vector_mode: "lexical" } }),
      );
      const requests: object[] = [];
      await page.route("**/api/chat/stream", (route) => {
        const i = requests.push(route.request().postDataJSON()) - 1;
        const stage = [
          {
            kind: "preview",
            message: "Review",
            data: {
              ...cart,
              expires_at,
              delivery_address: { address_line: "Test Street", city: "Pune" },
              estimated_delivery_time: expires_at,
              diet: "veg",
              excluded_allergens: [],
              requires_additional_confirmation: true,
            },
          },
          {
            kind: "second_approval",
            message: "Separate approval needed.",
            data: { expires_at, total_paise: cart.total_paise },
          },
          {
            kind: "error",
            message: "Outcome unknown. Check your orders.",
            data: {},
          },
        ][i];
        const reply = {
          conversation_id: "thread",
          message_id: "prompt-" + i,
          ...stage,
        };
        const frame = (event: string, n: number, data: object) =>
          "id: " +
          reply.message_id +
          ":" +
          n +
          "\r\nevent: " +
          event +
          "\r\ndata: " +
          JSON.stringify({
            conversation_id: reply.conversation_id,
            message_id: reply.message_id,
            data,
          }) +
          "\r\n\r\n";
        return route.fulfill({
          contentType: "text/event-stream",
          body:
            frame("message_start", 1, {}) +
            frame("assistant_delta", 2, { text: stage.message }) +
            frame("assistant_delta", 2, { text: stage.message }) +
            frame("message_end", 3, { committed: true, reply }),
        });
      });
      await page.goto("/genie");
      await page.locator(".float-cart").click();
      const sheet = page.getByRole("dialog");
      await expect(sheet).toContainText("soy");
      await sheet.getByText("Review order").click();
      const approve = page.getByRole("button", { name: /Confirm order/ });
      if (expired) {
        await expect(page.getByText("Review again")).toBeVisible();
        await expect(approve).toHaveCount(0);
        expect(requests).toHaveLength(1);
        return;
      }
      await expect(approve).toBeEnabled();
      expect(requests).toEqual([{ message: "Place the order" }]);
      await approve.evaluate((button: HTMLButtonElement) => {
        button.click();
        button.click();
      });
      const second = page.getByRole("button", { name: /Confirm again/ });
      await expect(second).toBeVisible();
      expect(requests[1]).toEqual({
        message: "Yes",
        conversation_id: "thread",
        reply_to: "prompt-0",
      });
      await page.screenshot({ path: info.outputPath("mobile-approval.png") });
      await audit(page);
      expect(requests).toHaveLength(2);
      await second.click();
      await expect(page.locator(".response").last()).toContainText(
        "Outcome unknown",
      );
      expect(requests[2]).toEqual({
        message: "Yes",
        conversation_id: "thread",
        reply_to: "prompt-1",
      });
      expect(requests).toHaveLength(3);
      await expect(page.getByText("Track order")).toHaveCount(0);
    },
  );
}

test("real menu and cart enforce availability and use versioned quantity controls", async ({
  page,
}) => {
  await page.goto("/explore");
  const first = page.locator(".venue a").first();
  await expect(first).toBeVisible({ timeout: 30000 });
  const open = page
    .locator(".venue")
    .filter({ hasNot: page.locator(".closed") });
  if ((await open.count()) === 0) {
    await first.click();
    await expect(page.locator(".menu-head")).toContainText("Closed");
    await expect(page.locator(".menu-item button.add")).toHaveCount(0);
    return;
  }
  await open.first().locator("a").click();
  await page.locator(".menu-item button.add").first().click();
  await page
    .locator(".menu-item .stepper")
    .getByRole("button", { name: /Increase/ })
    .click();
  await expect(page.locator(".menu-item .stepper")).toHaveText("2");
  await page.locator(".topbar .bag").click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toContainText("Subtotal");
  await sheet.getByRole("button", { name: /Decrease/ }).click();
  await expect(sheet.locator(".stepper")).toHaveText("1");
  await sheet.getByText("Review order").click();
  await expect(
    page.getByRole("button", { name: /Place order|Confirm order/ }),
  ).toBeVisible();
  await audit(page);
  await page.goto("/cart");
  await page.getByRole("button", { name: /Remove / }).click();
  await expect(page.getByText("Nothing in your cart yet")).toBeVisible();
});

test("expired sessions clear cached data and guide the user back to login", async ({
  page,
}) => {
  await page.route("**/api/session", (route) =>
    route.fulfill({ status: 401, json: { error: { code: "UNAUTHORIZED" } } }),
  );
  await page.goto("/genie");
  await expect(page.getByText("Session expired. Sign in again.")).toBeVisible();
  await expect(page.getByLabel("Message Genie")).toHaveCount(0);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test("truncated SSE never enables decisions or replays messages", async ({
  page,
}) => {
  let posts = 0;
  await page.route("**/api/chat/stream", (route) => {
    posts++;
    const frames = ["message_start", "order_preview", "confirmation_required"];
    const body = frames
      .map(
        (type, i) =>
          "id: m:" +
          (i + 1) +
          "\nevent: " +
          type +
          "\ndata: " +
          JSON.stringify({ conversation_id: "c", message_id: "m", data: {} }) +
          "\n\n",
      )
      .join("");
    return route.fulfill({ contentType: "text/event-stream", body });
  });
  await page.goto("/genie");
  await page.getByLabel("Message Genie").fill("checkout");
  await page.getByLabel("Send message").click();
  await expect(page.getByText("Check orders")).toBeVisible();
  await expect(page.locator(".decision button")).toHaveCount(0);
  expect(posts).toBe(1);
});

test("guest 503 wake-up shows a cold-start message distinct from offline errors", async ({
  page,
}) => {
  let step: "json503" | "html503" | "abort" = "json503";
  let guestCalls = 0;
  await page.route("**/api/guest", (route) => {
    guestCalls++;
    if (step === "json503") {
      return route.fulfill({
        status: 503,
        json: { error: { code: "BACKEND_STARTING" } },
      });
    }
    if (step === "html503") {
      return route.fulfill({
        status: 503,
        contentType: "text/html",
        body: "<h1>Starting</h1>",
      });
    }
    return route.abort();
  });
  await page.goto("/");
  await expect.poll(() => guestCalls).toBe(1);
  await expect(
    page.getByText(
      "Waking up Twiggy’s server — please wait ~1 min and retry.",
    ),
  ).toBeVisible();

  step = "html503";
  await page.getByRole("button", { name: "Retry" }).click();
  await expect.poll(() => guestCalls).toBe(2);
  await expect(
    page.getByText(
      "Waking up Twiggy’s server — please wait ~1 min and retry.",
    ),
  ).toBeVisible();

  step = "abort";
  await page.getByRole("button", { name: "Retry" }).click();
  await expect.poll(() => guestCalls).toBe(3);
  await expect(
    page.getByText("Couldn’t reach Twiggy. Check your connection and try again."),
  ).toBeVisible();
});

test("accidentally pasted credentials are hidden from chat bubbles and titles", async ({
  page,
}) => {
  await page.goto("/genie");
  await page
    .getByLabel("Message Genie")
    .fill("api_key=example-sensitive-input");
  await page.getByLabel("Send message").click();
  await expect(page.locator(".response")).toContainText(
    "Please keep credentials out of chat",
  );
  await expect(page.locator("body")).not.toContainText(
    "example-sensitive-input",
  );
});
