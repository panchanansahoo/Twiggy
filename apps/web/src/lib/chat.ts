import { readEvents } from "./events";
import { api, send, type Dish, type Cart } from "./shop";
import type { Review } from "@/app/checkout/api";

export type Preview = Omit<Review, "confirmation_id"> & {
  cart_version: number;
};
export type Tool = { name: string; outcome: string; duration_ms: number };
export type ProfileUpdate = {
  diet?: string | null;
  add_allergens?: string[];
  remove_allergens?: string[];
  budget?: number | null;
  clear_budget?: boolean;
  city?: string | null;
  loosens_safety?: boolean;
};
export type ConversationSummary = {
  conversation_id: string;
  title: string;
  summary_text: string;
  last_intent: string;
  last_cuisine?: string | null;
  last_restaurant_id?: string | null;
  last_restaurant_name?: string | null;
  updated_at: string;
};
type Payload = {
  language?: string;
  kind: string;
  data: {
    dishes?: (Dish & { dish_id: string; reasons?: string[] })[];
    replacement_for?: string;
    order_id?: string;
    expires_at?: string;
    total_paise?: number;
    cart_version?: number;
    profile_update?: ProfileUpdate;
    action?: string;
  };
  metrics: { mode: string; tool_calls: number };
};
export type Message = {
  message_id: string;
  message: string;
  role: "user" | "assistant";
  data?: Payload;
  tools?: Tool[];
};
export type Thread = { conversation_id: string; updated_at: string };
type Reply = Payload & {
  conversation_id: string;
  message_id: string;
  message: string;
};
export const history = (id: string) =>
  api<{
    messages: Message[];
    pending_confirmation: string | null;
    in_progress: boolean;
  }>("conversations/" + id);
export const approval = (entry?: Message) =>
  entry?.data?.kind === "preview" || entry?.data?.kind === "second_approval";
type Handlers = {
  input_mode?: "voice" | "text";
  language?: string;
  start: (id: string) => void;
  progress: (text: string, tools: Tool[]) => void;
  cart: (value?: Cart) => void;
  signal: AbortSignal;
};
type Envelope = {
  conversation_id: string;
  message_id: string;
  data: {
    text?: string;
    attempt?: number;
    name?: string;
    duration_ms?: number;
    outcome?: string;
    committed?: boolean;
    reply?: Reply;
    cart?: Cart;
    refresh?: boolean;
  };
};

// A POST is never replayed. Only a complete, correlated message_end can authorize UI actions.
export async function chat(
  message: string,
  conversation_id: string | undefined,
  reply_to: string | undefined,
  handlers: Handlers,
) {
  const response = await send(
    "chat/stream",
    "POST",
    {
      message,
      conversation_id,
      reply_to,
      language: handlers.language,
      input_mode: handlers.input_mode,
    },
    AbortSignal.any([handlers.signal, AbortSignal.timeout(72000)]),
  );
  let text = "",
    sequence = 0,
    turn = "",
    thread = conversation_id;
  const tools: Tool[] = [];
  let final: Reply | undefined;
  for await (const frame of readEvents(response)) {
    const {
      conversation_id: cid,
      message_id: mid,
      data,
    }: Envelope = JSON.parse(frame.data);
    const n = Number(frame.id.split(":")[1]);
    if (
      !mid ||
      !cid ||
      !data ||
      (thread && cid !== thread) ||
      (turn && mid !== turn) ||
      frame.id !== mid + ":" + n ||
      !Number.isSafeInteger(n) ||
      n <= 0
    )
      throw new Error("Invalid event identity");
    if (n <= sequence) continue;
    if (final) throw new Error("Unexpected event after message_end");
    if (n !== ++sequence || (n === 1) !== (frame.event === "message_start"))
      throw new Error("Stream gap");
    switch (frame.event) {
      case "message_start":
        turn = mid;
        thread = cid;
        handlers.start(cid);
        break;
      case "assistant_delta":
        if (typeof data.text !== "string") throw new Error("Invalid text");
        text += data.text;
        handlers.progress(text, [...tools]);
        break;
      case "tool_started":
        if (data.attempt !== tools.length + 1 || !data.name)
          throw new Error("Invalid tool");
        tools.push({ name: data.name, duration_ms: 0, outcome: "RUNNING" });
        handlers.progress(text, [...tools]);
        break;
      case "tool_completed":
      case "tool_failed": {
        const i = (data.attempt ?? 0) - 1;
        if (
          !data.name ||
          tools[i]?.name !== data.name ||
          tools[i]?.outcome !== "RUNNING" ||
          !data.outcome ||
          typeof data.duration_ms !== "number"
        )
          throw new Error("Unmatched tool");
        tools[i] = {
          name: data.name,
          outcome: data.outcome,
          duration_ms: data.duration_ms,
        };
        handlers.progress(text, [...tools]);
        break;
      }
      case "cart_updated":
        if (
          data.cart &&
          (!Array.isArray(data.cart.items) ||
            !Number.isSafeInteger(data.cart.cart_version))
        )
          throw new Error("Invalid cart");
        handlers.cart(data.cart);
        break;
      case "message_end": {
        const reply = data.reply;
        if (
          !data.committed ||
          !reply ||
          reply.conversation_id !== thread ||
          reply.message_id !== turn ||
          reply.message !== text
        )
          throw new Error("Uncommitted message");
        // Drain the finite POST to EOF so a normal completion is not sent as a browser cancellation.
        final = reply;
        break;
      }
      // Typed result events are projections of the authoritative reply. No speculative decisions.
    }
  }
  if (!final) throw new Error("Incomplete turn");
  return { reply: final, tools };
}
