import type { Page } from "@playwright/test";
// Control browser events only. Chat still uses the local session and streaming endpoint.
export async function setupSpeech(page: Page) {
  await page.addInitScript(() => {
    class Recognition {
      lang = "";
      start() {
        Object.assign(window, { recognition: this });
        this.onstart?.();
      }
      stop() {
        this.onend?.();
      }
      abort() {
        this.onend?.();
      }
      onstart?: () => void;
      onend?: () => void;
    }
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      value: class {
        constructor(public text: string) {}
      },
    });
    const synth = {
      getVoices: () => ["hi-IN", "en-IN", "bn-IN"].map((lang) => ({ lang })),
      speak: (u: SpeechSynthesisUtterance) => {
        document.body.dataset.read = u.lang + " " + u.text;
      },
      cancel: () => {
        document.body.dataset.read = "";
      },
      pause: () => {
        document.body.dataset.paused = "yes";
      },
      resume: () => {
        document.body.dataset.paused = "no";
      },
    };
    Object.defineProperty(window, "SpeechRecognition", { value: Recognition });
    Object.defineProperty(window, "speechSynthesis", { value: synth });
  });
}
export async function words(page: Page, text: string, confidence = 1) {
  await page.evaluate(
    ({ text, confidence }) => {
      const engine = Reflect.get(window, "recognition");
      engine.onresult({
        results: [
          Object.assign([{ transcript: text, confidence }], { isFinal: true }),
        ],
      });
    },
    { text, confidence },
  );
}
