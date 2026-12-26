import { readEvents } from "@/lib/events";
import { apiBase } from "@/lib/api";
import { Rejection } from "../checkout/api";

export const labels = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
export type State = keyof typeof labels;
export type Change = {
  order_id: string;
  sequence: number;
  status: State;
  created_at: string;
};
export type Summary = {
  order_id: string;
  estimated_delivery_time?: string | null;
  placed_at: string;
  restaurant: { name: string };
  status: State;
  total_paise: number;
};
export type Page = {
  orders: Summary[];
  total: number;
  page: number;
  page_size: number;
};
export type Tracking = Summary & { history: Change[]; can_cancel: boolean };
export type SafetyCertificate = {
  effective_diet: string | null;
  excluded_allergens: string[];
  profile_budget_paise: number | null;
  order_budget_paise: number | null;
  total_paise: number;
  fees_paise: number;
  budget_passed: boolean;
  approval_stages_required: number;
  approval_stages_completed: number;
  confirmed_at: string | null;
  second_confirmed_at: string | null;
  opening_hours_verified: boolean;
  description_excluded: boolean;
  verification_code: string;
};
export type Details = Tracking & {
  items: {
    dish_id: string;
    name: string;
    quantity: number;
    line_total_paise: number;
  }[];
  fees_paise: number;
  delivery_address: { address_line: string; city: string } | null;
  safety_certificate?: SafetyCertificate | null;
};

export const terminal = (state: State) =>
  state === "CANCELLED" || state === "DELIVERED";

export function stamp(iso: string) {
  return new Date(iso).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  });
}

function request(
  path: string,
  token: string,
  signal: AbortSignal,
  headers = {},
) {
  return fetch((token ? apiBase : "") + "/api/orders" + path, {
    cache: "no-store",
    credentials: token ? "omit" : "same-origin",
    redirect: "error",
    signal,
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : { "X-Twiggy": "web" }),
      ...headers,
    },
  });
}

function check(response: Response) {
  if (response.status === 401)
    throw new Rejection("Your session has ended. Sign in again.");
  if (response.status === 404)
    throw new Rejection("This order is unavailable.");
  if (!response.ok) throw new Error("Order service unavailable");
}

export async function read<T>(
  path: string,
  token: string,
  signal?: AbortSignal,
): Promise<T> {
  const timeout = AbortSignal.timeout(15000);
  const result = await request(
    path,
    token,
    signal ? AbortSignal.any([signal, timeout]) : timeout,
  );
  check(result);
  return result.json();
}

// Native EventSource cannot attach the bearer header. Parse the server's
// single-line JSON frames across arbitrary UTF-8 chunk boundaries.
async function* subscribe(
  id: string,
  token: string,
  cursor: number,
  signal: AbortSignal,
  ready: () => void,
) {
  const idle = new AbortController();
  const abort = () => idle.abort();
  let timer = setTimeout(abort, 75000);
  try {
    const result = await request(
      "/" + id + "/events",
      token,
      AbortSignal.any([signal, idle.signal]),
      {
        Accept: "text/event-stream",
        "Last-Event-ID": String(cursor),
      },
    );
    check(result);
    ready();
    for await (const frame of readEvents(result, () => {
      clearTimeout(timer);
      timer = setTimeout(abort, 75000);
    })) {
      if (frame.event !== "status") continue;
      const change: Change = JSON.parse(frame.data);
      if (
        change.order_id !== id ||
        !Object.hasOwn(labels, change.status) ||
        !Number.isInteger(change.sequence)
      )
        throw new Error("Invalid event");
      yield change;
    }
  } finally {
    clearTimeout(timer);
  }
}

export function watch(
  token: string,
  id: string,
  initial: number,
  onEvent: (event: Change) => void,
  onConnection: (message: string) => void,
) {
  const controller = new AbortController();
  const signal = controller.signal;
  let timer: ReturnType<typeof setTimeout>;
  let cursor = initial;
  async function reconnect() {
    try {
      for await (const change of subscribe(id, token, cursor, signal, () =>
        onConnection("Live updates"),
      )) {
        if (signal.aborted) return;
        if (change.sequence <= cursor) continue;
        if (change.sequence !== cursor + 1) throw new Error("Missing update");
        cursor = change.sequence;
        onEvent(change);
        if (terminal(change.status)) return;
      }
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof Rejection) {
        onConnection(error.message);
        return;
      }
    }
    if (signal.aborted) return;
    onConnection("Reconnecting…");
    timer = setTimeout(reconnect, 1500);
  }
  void reconnect();
  return () => {
    clearTimeout(timer);
    controller.abort();
  };
}
