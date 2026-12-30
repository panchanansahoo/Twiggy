import { apiBase } from "@/lib/api";

export type Review = {
  confirmation_id: string;
  cart_version: number;
  expires_at: string;
  restaurant: { name: string };
  items: {
    id: string;
    quantity: number;
    name: string;
    unit_price_paise: number;
    line_total_paise: number;
  }[];
  delivery_address: { address_line: string; city: string };
  subtotal_paise: number;
  fees_paise: number;
  total_paise: number;
  estimated_delivery_time: string;
  eta_minutes: number;
  requires_additional_confirmation: boolean;
  warnings: string[];
  diet: string;
  excluded_allergens: string[];
};

export type Challenge = {
  status: "additional_confirmation_required";
  challenge_id: string;
  expires_at: string;
  total_paise: number;
  requires_password_step_up?: boolean;
};

export type Result =
  | { status: "declined" }
  | {
      status: "placed";
      order_id: string;
      total_paise: number;
      estimated_delivery_time: string;
    };

export class Rejection extends Error {}

export async function post<T>(
  path: string,
  body: object,
  token?: string,
  key?: string,
): Promise<T> {
  const response = await fetch((token === "" ? "" : apiBase) + "/api/" + path, {
    method: "POST",
    cache: "no-store",
    credentials: token === "" ? "same-origin" : "omit",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
    headers: {
      "Content-Type": "application/json",
      ...(token === ""
        ? { "X-Twiggy": "web" }
        : token
          ? { Authorization: "Bearer " + token }
          : {}),
      ...(key && { "Idempotency-Key": key }),
    },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    if (response.status >= 500) throw new Error();
    if (response.status === 401)
      throw new Rejection("Check your sign-in details or use a fresh token.");
    if (data.error?.code === "EMPTY_CART")
      throw new Rejection("Your cart is empty. Add a dish before checkout.");
    throw new Rejection(data.error?.message || "Unable to complete this step.");
  }
  return data;
}

// Format integer paise without rounding through a floating-point rupee value.
export function rupees(paise: number, grouped = true) {
  if (!Number.isSafeInteger(paise) || paise < 0)
    throw new Error("Invalid amount");
  const whole = BigInt(paise) / 100n;
  const fraction = (BigInt(paise) % 100n).toString().padStart(2, "0");
  return (
    (grouped ? "₹" + whole.toLocaleString("en-IN") : whole.toString()) +
    "." +
    fraction
  );
}

export function arrival(iso: string) {
  return (
    new Date(iso).toLocaleTimeString("en-IN", {
      hour: "numeric",
      minute: "2-digit",
      timeZone: "Asia/Kolkata",
    }) + " IST"
  );
}
