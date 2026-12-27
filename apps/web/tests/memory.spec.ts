import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const headers = { "X-Twiggy": "web" };

test("memory proxy routes enforce auth and narrow allowlist", async ({
  request,
}) => {
  expect((await request.get("/api/memories", { headers })).status()).toBe(401);
  expect(
    (await request.get("/api/conversations/summaries", { headers })).status(),
  ).toBe(401);
  expect(
    (await request.get("/api/memories/not-a-uuid", { headers })).status(),
  ).toBe(404);
  expect(
    (
      await request.delete("/api/conversations/not-a-uuid/summary", { headers })
    ).status(),
  ).toBe(404);
});

test("profile memory UI supports adding, pinning, deleting notes and safety errors", async ({
  page,
}) => {
  const email = "mem-" + randomUUID() + "@example.com";
  const password = randomUUID();
  await page.goto("/signup");
  await page.getByLabel("Name", { exact: true }).fill("Memory Tester");
  await page.locator("[name=email]").fill(email);
  await page.locator("[name=password]").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(
    page.getByRole("heading", { name: "Make it yours" }),
  ).toBeVisible();

  await page.goto("/profile");
  const section = page.locator("section[aria-labelledby='meal-memory']");
  await expect(
    section.getByRole("heading", { name: /Remembered notes/i }),
  ).toBeVisible({ timeout: 30000 });
  await expect(
    section.getByText(/Lexical recall|Semantic recall/i),
  ).toBeVisible();

  await section.getByLabel("Preference note").fill("Likes crispy dosa");
  await section.getByRole("button", { name: "Add note" }).click();
  await expect(section.getByText("Likes crispy dosa")).toBeVisible();
  await expect(section.getByText("Explicit")).toBeVisible();

  // Safety terms must be rejected server-side.
  await section.getByLabel("Preference note").fill("Allergic to peanuts");
  await section.getByRole("button", { name: "Add note" }).click();
  await expect(section.getByRole("alert")).toBeVisible();

  await section.getByRole("button", { name: "Unpin memory note" }).click();
  await expect(
    section.getByRole("button", { name: "Pin memory note" }),
  ).toBeVisible();

  await section
    .getByRole("button", { name: "Delete Likes crispy dosa" })
    .click();
  await expect(section.getByText("Likes crispy dosa")).toHaveCount(0);
});
