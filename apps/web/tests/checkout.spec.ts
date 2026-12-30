import { expect, test, type Page } from "@playwright/test";

function preview(total: number) {
  return {
    confirmation_id: "server-review",
    expires_at: new Date(Date.now() + 300000).toISOString(),
    estimated_delivery_time: new Date(Date.now() + 2400000).toISOString(),
    eta_minutes: 40,
    restaurant: { name: "Cedar Kitchen" },
    items: [{ id: "line", name: "Thali <script>", quantity: 2, unit_price_paise: 100000, line_total_paise: 200000 }],
    subtotal_paise: 200000, fees_paise: total - 200000, total_paise: total,
    delivery_address: { address_line: "12 Lake Road", city: "Bengaluru" },
    diet: "veg", excluded_allergens: ["peanuts"],
    requires_additional_confirmation: total > 200000,
    warnings: ["Test order. No payment or delivery will take place."],
  };
}

async function openCart(page: Page, review: ReturnType<typeof preview>) {
  await page.route("**/api/orders/preview", route => {
    expect(route.request().headers().authorization).toBe("Bearer test-client");
    return route.fulfill({ json: review });
  });
  const response = await page.goto("/checkout");
  expect(response?.headers()["x-frame-options"]).toBe("DENY");
  await page.getByRole("button", { name: "Use an access token" }).click();
  await page.getByLabel("Access token").fill("test-client");
  await page.getByRole("button", { name: "Review cart" }).click();
  await expect(page.getByText("Thali <script>")).toBeVisible();
}

for (const width of [320, 768, 1024, 1440]) {
  test(`high value checkout waits for a separate decision at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 950 });
    const review = preview(200100);
    const keys: string[] = [];
    await page.route("**/api/orders/place", async route => {
      const request = route.request();
      const body = request.postDataJSON();
      keys.push(request.headers()["idempotency-key"]);
      const approval = { action: "approve", confirmation_id: "server-review" };
      if (keys.length === 1) {
        expect(body).toEqual(approval);
        return route.fulfill({ json: {
          status: "additional_confirmation_required", challenge_id: "server-challenge",
          expires_at: new Date(Date.now() + 90000).toISOString(), total_paise: 200100,
        } });
      }
      expect(body).toEqual({ ...approval, challenge_id: "server-challenge", approved_total_paise: 200100 });
      if (keys.length === 2) return route.abort("failed");
      return route.fulfill({ json: { status: "placed", order_id: "once", total_paise: 200100,
        estimated_delivery_time: review.estimated_delivery_time } });
    });
    await openCart(page, review);
    expect(keys).toHaveLength(0);
    await page.getByRole("button", { name: "Confirm order" }).click();
    const submit = page.getByRole("button", { name: "Approve and place order" });
    await expect(submit).toBeDisabled();
    const input = page.getByLabel(/Re-enter/);
    await input.fill("2000.00");
    await expect(submit).toBeDisabled();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({ path: info.outputPath("second-approval.png"), fullPage: true });
    await input.fill("2001.00");
    expect(keys).toHaveLength(1);
    await submit.click();
    await page.getByRole("button", { name: "Retry same decision" }).click();
    await expect(page.getByRole("heading", { name: "Order placed" })).toBeVisible();
    expect(keys).toHaveLength(3);
    expect(keys.every(Boolean)).toBe(true);
    expect(keys[0]).not.toBe(keys[1]);
    expect(keys[1]).toBe(keys[2]);
    expect(page.url()).toMatch(/\/checkout$/);
    const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]));
    expect(storage).not.toMatch(/server-review|server-challenge|test-client/);
  });
}

test("decline leaves the cart intact", async ({ page }) => {
  await page.route("**/api/orders/place", route => {
    expect(route.request().postDataJSON()).toEqual({ action: "decline", confirmation_id: "server-review" });
    return route.fulfill({ json: { status: "declined" } });
  });
  await openCart(page, preview(200000));
  await expect(page.getByRole("button", { name: "Place order" })).toBeEnabled();
  await page.getByRole("button", { name: "Decline" }).click();
  await expect(page.getByText("Your items are still in your cart.")).toBeVisible();
});

test("expired review cannot be submitted", async ({ page }) => {
  await openCart(page, { ...preview(200000), expires_at: new Date(0).toISOString() });
  await expect(page.getByRole("main").getByRole("alert")).toContainText("expired");
  await expect(page.getByRole("button", { name: "Place order" })).toHaveCount(0);
});


test("account checkout submits one explicit approval at exactly ₹2,000", async ({ page }) => {
  const review = preview(200000);
  let decisions = 0;
  await page.route("**/api/auth/login", route => {
    const credentials = route.request().postDataJSON();
    expect(credentials.email).toBe("checkout@example.org");
    expect(credentials.password).toBeTruthy();
    return route.fulfill({ json: { access_token: "test-account" } });
  });
  await page.route("**/api/orders/preview", route => {
    expect(route.request().headers().authorization).toBe("Bearer test-account");
    return route.fulfill({ json: review });
  });
  await page.route("**/api/orders/place", route => {
    decisions += 1;
    expect(route.request().postDataJSON()).toEqual({ confirmation_id: "server-review", action: "approve" });
    return route.fulfill({ json: {
      status: "placed", total_paise: 200000, order_id: "example-order",
      estimated_delivery_time: review.estimated_delivery_time,
    } });
  });
  await page.goto("/status");
  await page.getByRole("link", { name: "Checkout" }).click();
  await page.getByLabel("Email address").fill("checkout@example.org");
  await page.getByLabel("Password").fill(crypto.randomUUID());
  await page.getByRole("button", { name: "Review cart" }).click();
  await expect(page.getByText("Final approval")).toBeVisible();
  expect(decisions).toBe(0);
  await page.getByRole("button", { name: "Place order" }).click();
  await expect(page.getByText("Order ID example-order")).toBeVisible();
  expect(decisions).toBe(1);
});

test("high value password step-up requires password and never stores it", async ({ page }) => {
  const review = preview(200100);
  const stepUpPassword = "StepUp-Test-Password-99!";
  let calls = 0;
  await page.route("**/api/orders/place", async (route) => {
    calls += 1;
    const body = route.request().postDataJSON();
    if (calls === 1) {
      expect(body).toEqual({ confirmation_id: "server-review", action: "approve" });
      return route.fulfill({
        json: {
          status: "additional_confirmation_required",
          challenge_id: "server-challenge",
          expires_at: new Date(Date.now() + 90000).toISOString(),
          total_paise: 200100,
          requires_password_step_up: true,
        },
      });
    }
    expect(body).toEqual({
      confirmation_id: "server-review",
      action: "approve",
      challenge_id: "server-challenge",
      approved_total_paise: 200100,
      current_password: stepUpPassword,
    });
    return route.fulfill({
      json: {
        status: "placed",
        order_id: "stepup-order",
        total_paise: 200100,
        estimated_delivery_time: review.estimated_delivery_time,
      },
    });
  });
  await openCart(page, review);
  await page.getByRole("button", { name: "Confirm order" }).click();
  const submit = page.getByRole("button", { name: "Approve and place order" });
  await expect(submit).toBeDisabled();
  await page.getByLabel(/Re-enter/).fill("2001.00");
  await expect(submit).toBeDisabled();
  const pw = page.getByLabel(/Current password/);
  await expect(pw).toHaveAttribute("type", "password");
  await pw.fill(stepUpPassword);
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page.getByText("Order ID stepup-order")).toBeVisible();
  expect(calls).toBe(2);
  const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]));
  expect(storage).not.toContain(stepUpPassword);
  expect(page.url()).not.toContain(stepUpPassword);
});
