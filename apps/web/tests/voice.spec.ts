import { expect, test } from "@playwright/test";

import { setupSpeech, words } from "./speech";
test("push to talk always stages editable text and uses the authenticated stream", async ({
  page,
}) => {
  await setupSpeech(page);
  await page.setViewportSize({ width: 360, height: 780 });
  let posts = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/chat/stream")) posts++;
  });
  await page.goto("/genie");
  await page.getByLabel("Conversation language").selectOption("hi");
  const mic = page.getByLabel("Start voice input");
  const box = page.getByLabel("Message Genie");
  await mic.click();
  await expect(page.getByText(/Listening…/)).toBeVisible();
  await words(page, "हाँ");
  await page.getByLabel("Cancel recording").click();
  await expect(box).toHaveValue("");
  await mic.click();
  await words(page, "कार्ट दिखाओ", 0.45);
  await page.getByLabel("Stop recording").click();
  await expect(box).toHaveValue("कार्ट दिखाओ");
  await expect(page.getByLabel("Send message")).toBeDisabled();
  await box.fill("कार्ट दिखाओ।");
  expect(posts).toBe(0);
  const pending = page.waitForRequest("**/chat/stream");
  await page.getByLabel("Send message").click();
  expect((await pending).postDataJSON()).toMatchObject({
    input_mode: "voice",
    message: "कार्ट दिखाओ।",
    language: "hi",
  });
  await expect(page.locator(".response").last()).toContainText("कार्ट खाली", {
    timeout: 30000,
  });
  await page.getByLabel("Play response").click();
  await expect(page.locator("body")).toHaveAttribute(
    "data-read",
    /hi-IN कार्ट/,
  );
  await page.getByLabel("Pause response").click();
  await expect(page.locator("body")).toHaveAttribute("data-paused", "yes");
  await page.getByLabel("Resume response").click();
  await expect(page.locator("body")).toHaveAttribute("data-paused", "no");
  await page.getByLabel("Stop response", { exact: true }).click();
  await page.getByLabel("Read new replies aloud").click();
  await expect(page.getByLabel("Read new replies aloud")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
});
test("denial, failed recognition and late callbacks never overwrite a draft", async ({
  page,
}) => {
  await setupSpeech(page);
  await page.goto("/genie");
  const box = page.getByLabel("Message Genie");
  await box.fill("my draft");
  await page.getByLabel("Start voice input").click();
  await page.evaluate(() => {
    const rec = Reflect.get(window, "recognition");
    const late = rec.onresult;
    rec.onerror({ error: "not-allowed" });
    late({
      results: [
        Object.assign([{ transcript: "yes", confidence: 1 }], {
          isFinal: true,
        }),
      ],
    });
  });
  await expect(page.getByText(/Microphone access denied/)).toBeVisible();
  await expect(box).toHaveValue("my draft");
  await expect(page.getByLabel("Send message")).toBeEnabled();
});
test("unsupported browser keeps keyboard ordering", async ({ page }) => {
  await page.addInitScript(() => {
    for (const name of [
      "SpeechRecognition",
      "webkitSpeechRecognition",
      "speechSynthesis",
    ])
      Object.defineProperty(window, name, { value: undefined });
  });
  await page.goto("/genie");
  await expect(page.getByLabel("Start voice input")).toBeDisabled();
  await expect(page.getByLabel("Read new replies aloud")).toBeDisabled();
  await page.getByLabel("Message Genie").fill("Show my cart");
  await expect(page.getByLabel("Send message")).toBeEnabled();
});

test("holding the mic stops on release and never submits", async ({ page }) => {
  await setupSpeech(page);
  await page.goto("/genie");
  const mic = page.getByLabel("Start voice input");
  await expect(mic).toBeEnabled();
  await mic.hover();
  await page.mouse.down();
  await expect(page.getByLabel("Stop recording")).toBeVisible();
  await words(page, "Order ka status kya hai?");
  // Hold longer than the 400 ms tap threshold.
  await page.waitForTimeout(450);
  await page.mouse.up();
  await expect(page.getByLabel("Message Genie")).toHaveValue(
    "Order ka status kya hai?",
  );
  await expect(page.locator(".user-line")).toHaveCount(0);
});
