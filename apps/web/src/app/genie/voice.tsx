"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  Languages,
  Mic,
  Pause,
  Play,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import type { Message } from "@/lib/chat";

const locales = {
  auto: "en-IN",
  en: "en-IN",
  hi: "hi-IN",
  hinglish: "hi-IN",
  bn: "bn-IN",
};
type Language = keyof typeof locales;
type Result = {
  isFinal: boolean;
  0: { transcript: string; confidence: number };
};
type Engine = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  start(): void;
  stop(): void;
  abort(): void;
  onstart?: () => void;
  onend?: () => void;
  onresult?: (event: { results: ArrayLike<Result> }) => void;
  onerror?: (event: { error: string }) => void;
};
type Constructor = new () => Engine;
function recognition() {
  const browser = window as Window & {
    SpeechRecognition?: Constructor;
    webkitSpeechRecognition?: Constructor;
  };
  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
}
const problems: Record<string, string> = {
  "not-allowed":
    "Microphone access denied. Allow it in site settings or type instead.",
  "service-not-allowed": "Speech permission denied. Type instead.",
  "audio-capture": "Microphone unavailable. Check your device or type instead.",
  "language-not-supported":
    "Recognition is unavailable for this language. Type instead.",
  network: "Speech service offline. Check your connection or type instead.",
  "no-speech": "No speech heard. Try again or type.",
};
function abort(engine: Engine | null) {
  try {
    engine?.abort();
  } catch {
    /* Already disconnected. */
  }
}

const subscribe = () => () => {};
export function useVoice(draft: string, setDraft: (value: string) => void) {
  const [language, setLanguage] = useState<Language>("auto");
  const checked = useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
  const available = {
    mic: checked && !!(window.isSecureContext && recognition()),
    speaker:
      checked && !!(window.speechSynthesis && window.SpeechSynthesisUtterance),
    checked,
  };
  const [capture, setCapture] = useState<
    "idle" | "starting" | "listening" | "stopping"
  >("idle");
  const [playback, setPlayback] = useState<"idle" | "playing" | "paused">(
    "idle",
  );
  const [status, setStatus] = useState("");
  const [interim, setInterim] = useState("");
  const [spoken, setSpoken] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [automatic, setAutomatic] = useState(false);
  const autoEnabled = useRef(false);
  const session = useRef<Engine | null>(null);
  const utterance = useRef<SpeechSynthesisUtterance | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const press = useRef(0);
  const recording = capture !== "idle";

  function stopAudio() {
    if (utterance.current) {
      utterance.current = null;
      window.speechSynthesis.cancel();
    }
    setPlayback("idle");
  }
  function play(text: string, replyLanguage?: string) {
    if (!available.speaker || !text || session.current || document.hidden)
      return;
    stopAudio();
    const locale =
      language === "auto" &&
      replyLanguage &&
      Object.hasOwn(locales, replyLanguage)
        ? locales[replyLanguage as Language]
        : locales[language];
    const synth = window.speechSynthesis;
    const voices = synth.getVoices();
    const target = locale.toLowerCase();
    const normalize = (tag: string) => tag.replaceAll("_", "-").toLowerCase();
    const voice =
      voices.find((v) => normalize(v.lang) === target) ??
      voices.find((v) => normalize(v.lang).startsWith(target.slice(0, 2)));
    if (voices.length && !voice) {
      setStatus(
        "No matching voice installed. Try another language or read the reply.",
      );
      return;
    }
    setStatus("");
    const item = new SpeechSynthesisUtterance(text);
    item.lang = locale;
    if (voice) item.voice = voice;
    utterance.current = item;
    function finish(error: boolean) {
      if (utterance.current !== item) return;
      utterance.current = null;
      setPlayback("idle");
      if (error) setStatus("Playback unavailable. Read the reply instead.");
    }
    item.onend = () => finish(false);
    item.onerror = () => finish(true);
    setPlayback("playing");
    try {
      if (synth.paused) synth.resume();
      synth.speak(item);
    } catch {
      finish(true);
    }
  }
  function cancel(message = "") {
    const active = session.current;
    session.current = null;
    window.clearTimeout(timer.current);
    abort(active);
    setCapture("idle");
    setStatus(message);
    setInterim("");
  }
  function start() {
    const Speech = recognition();
    if (!Speech || session.current) return;
    stopAudio();
    setStatus("");
    setCapture("starting");
    try {
      const engine = new Speech();
      session.current = engine;
      let final = "",
        unsure = false;
      engine.lang = locales[language];
      engine.continuous = false;
      engine.interimResults = true;
      engine.maxAlternatives = 1;
      engine.onstart = () => {
        if (session.current === engine)
          setCapture((current) =>
            current === "starting" ? "listening" : current,
          );
      };
      engine.onresult = ({ results }) => {
        if (session.current !== engine) return;
        const all = Array.from(results);
        const completed = all.filter((item) => item.isFinal);
        final = completed
          .map((item) => item[0].transcript.trim())
          .join(" ")
          .trim();
        unsure = completed.some(
          (item) => item[0].confidence > 0 && item[0].confidence < 0.75,
        );
        setInterim(all.map((item) => item[0].transcript).join(" "));
      };
      engine.onerror = ({ error }) => {
        if (session.current === engine)
          cancel(problems[error] ?? "Voice input stopped. Try typing instead.");
      };
      engine.onend = () => {
        if (session.current !== engine) return;
        session.current = null;
        window.clearTimeout(timer.current);
        setCapture("idle");
        setInterim("");
        if (!final) {
          setStatus(problems["no-speech"]);
          return;
        }
        const next = [draft.trim(), final].filter(Boolean).join(" ");
        if (next.length > 1500) {
          setStatus("That transcript is too long. Try a shorter phrase.");
          return;
        }
        setDraft(next);
        setSpoken(true);
        setUncertain(unsure);
        setStatus("");
      };
      timer.current = window.setTimeout(
        () => cancel("Listening timed out. Try again or type."),
        45000,
      );
      engine.start();
    } catch {
      cancel("Cannot start the microphone. Check permissions or type instead.");
    }
  }
  function stop() {
    const engine = session.current;
    if (!engine) return;
    setCapture("stopping");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(
      () => cancel("No final transcript. Try again or type."),
      5000,
    );
    try {
      engine.stop();
    } catch {
      cancel("Voice input stopped. Try typing instead.");
    }
  }
  function reset() {
    cancel();
    stopAudio();
    setSpoken(false);
    setUncertain(false);
  }
  useEffect(() => {
    function hide() {
      if (document.hidden) {
        cancel();
        stopAudio();
      }
    }
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") {
        cancel();
        stopAudio();
      }
    }
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("keydown", escape);
      window.clearTimeout(timer.current);
      const active = session.current;
      session.current = null;
      abort(active);
      if (utterance.current) {
        utterance.current = null;
        window.speechSynthesis.cancel();
      }
    };
  }, []);
  function edit(text: string) {
    if (!text) setSpoken(false);
    setStatus("");
    setUncertain(false);
    setDraft(text);
  }
  function micButton(disabled: boolean) {
    return (
      <>
        <button
          type="button"
          className={recording ? "mic live" : "mic"}
          aria-label={recording ? "Stop recording" : "Start voice input"}
          title={
            recording ? "Stop recording" : "Tap to talk or hold and release"
          }
          disabled={!available.mic || disabled || capture === "stopping"}
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            if (session.current) {
              press.current = 0;
              stop();
              return;
            }
            press.current = performance.now();
            start();
          }}
          onPointerUp={() => {
            if (press.current && performance.now() - press.current >= 400)
              stop();
            press.current = 0;
          }}
          onPointerCancel={() => cancel()}
          onContextMenu={(e) => e.preventDefault()}
          onClick={(e) => {
            if (!e.detail) {
              if (session.current) stop();
              else start();
            }
          }}
        >
          {recording ? (
            <Square size={16} fill="currentColor" />
          ) : (
            <Mic size={20} />
          )}
        </button>
        {recording && (
          <button
            type="button"
            className="mic cancel-recording"
            aria-label="Cancel recording"
            onClick={() => cancel()}
          >
            <X size={19} />
          </button>
        )}
      </>
    );
  }
  function controls(last: Message | undefined, busy: boolean) {
    const ready = last?.role === "assistant" && !busy;
    const transcriptNote = uncertain
      ? "Unclear speech. Edit the text or verify it below."
      : spoken
        ? "Check amounts, exclusions and quantities before sending."
        : "";
    return (
      <>
        <div className="speech-tools">
          <label>
            <Languages size={16} />
            <select
              aria-label="Conversation language"
              value={language}
              disabled={recording || busy}
              onChange={(e) => {
                stopAudio();
                setStatus("");
                setLanguage(e.target.value as Language);
              }}
            >
              <option value="auto">Auto · EN mic</option>
              <option value="en">English</option>
              <option value="hi">हिन्दी</option>
              <option value="hinglish">Hinglish</option>
              <option value="bn">বাংলা</option>
            </select>
          </label>
          <button
            type="button"
            disabled={!available.speaker}
            aria-pressed={automatic}
            aria-label={
              (automatic ? "Voice on" : "Voice off") +
              " · Read new replies aloud"
            }
            title="Read new replies aloud"
            onClick={() => {
              if (automatic) stopAudio();
              autoEnabled.current = !automatic;
              setAutomatic(!automatic);
            }}
          >
            {automatic ? <Volume2 size={18} /> : <VolumeX size={18} />}
            <span>{automatic ? "Voice on" : "Voice off"}</span>
          </button>
          {ready && available.speaker && (
            <div>
              {playback === "idle" ? (
                <button
                  type="button"
                  disabled={recording}
                  aria-label="Play response"
                  title="Play response"
                  onClick={() => play(last.message, last.data?.language)}
                >
                  <Play size={17} />
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    aria-label={
                      playback === "playing"
                        ? "Pause response"
                        : "Resume response"
                    }
                    onClick={() => {
                      if (playback === "playing") {
                        window.speechSynthesis.pause();
                        setPlayback("paused");
                      } else {
                        window.speechSynthesis.resume();
                        setPlayback("playing");
                      }
                    }}
                  >
                    {playback === "playing" ? (
                      <Pause size={17} />
                    ) : (
                      <Play size={17} />
                    )}
                  </button>
                  <button
                    type="button"
                    aria-label="Stop response"
                    onClick={stopAudio}
                  >
                    <Square size={15} />
                  </button>
                </>
              )}
            </div>
          )}
        </div>
        <div className="speech-notice" role="status">
          {recording ? (
            <>
              <strong>
                {capture === "starting"
                  ? "Requesting microphone…"
                  : capture === "listening"
                    ? "Listening…"
                    : "Finishing…"}
              </strong>{" "}
              {interim}
            </>
          ) : (
            status ||
            transcriptNote ||
            (available.checked && !available.mic
              ? "Voice input unavailable here. Type your message."
              : "")
          )}
        </div>
        {uncertain && !recording && (
          <button
            type="button"
            className="verify-text"
            onClick={() => setUncertain(false)}
          >
            I checked the transcript
          </button>
        )}
      </>
    );
  }
  return {
    spoken,
    uncertain,
    language,
    recording,
    edit,
    reset,
    micButton,
    controls,
    read: (text: string, lang?: string) => {
      if (autoEnabled.current) play(text, lang);
    },
  };
}
