import { expect, test } from "@playwright/test";

test("page responses emit unique nonce-based script CSP with zero violations", async ({
  page,
  request,
}) => {
  const first = await request.get("/");
  const second = await request.get("/");
  const csp1 = first.headers()["content-security-policy"] ?? "";
  const csp2 = second.headers()["content-security-policy"] ?? "";
  const m1 = /script-src 'self' 'nonce-([A-Za-z0-9+/=]+)' 'strict-dynamic'/.exec(csp1);
  const m2 = /script-src 'self' 'nonce-([A-Za-z0-9+/=]+)' 'strict-dynamic'/.exec(csp2);
  expect(m1, csp1).not.toBeNull();
  expect(m2, csp2).not.toBeNull();
  expect(m1![1]).not.toBe(m2![1]);
  expect(csp1).not.toMatch(/script-src[^;]*'unsafe-inline'/);
  expect(csp1).not.toMatch(/script-src[^;]*'unsafe-eval'/);
  expect(csp1).toContain("object-src 'none'");
  expect(csp1).toContain("frame-ancestors 'none'");

  const apiRes = await request.get("/api/groups", {
    headers: { "X-Twiggy": "web" },
  });
  expect(apiRes.headers()["content-security-policy"]).toBe(
    "default-src 'none'; frame-ancestors 'none'",
  );

  const violations: string[] = [];
  await page.addInitScript(() => {
    window.addEventListener("securitypolicyviolation", (event) => {
      console.error(
        `CSP_VIOLATION:${event.violatedDirective}:${event.blockedURI}`,
      );
    });
  });
  page.on("console", (msg) => {
    if (msg.type() === "error" && msg.text().includes("CSP_VIOLATION:")) {
      violations.push(msg.text());
    }
  });
  await page.goto("/");
  await expect(page.locator("header")).toBeVisible();
  expect(violations).toEqual([]);
});
