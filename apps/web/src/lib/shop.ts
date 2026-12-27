import { rupees } from "@/app/checkout/api";

export const cities = [
  "Bengaluru",
  "Chennai",
  "Delhi",
  "Hyderabad",
  "Mumbai",
  "Pune",
];
export const diets: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "All foods",
};
export const allergens = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
];
export const cuisines = [
  "Biryani",
  "North Indian",
  "South Indian",
  "Chinese",
  "Street Food",
  "Healthy",
  "Desserts",
  "Seafood",
];
export const prompts = [
  "Spicy vegetarian food under ₹300",
  "Something Jain for dinner",
  "Food arriving within 30 minutes",
  "Find peanut-free options",
  "Show top-rated biryani",
  "Something less spicy",
];
export type Profile = {
  id: string;
  name: string;
  email: string | null;
  city: string;
  diet: string;
  allergens: string[];
  is_evaluation: boolean;
  delivery_address: string | null;
  budget: number | null;
  lat: string | null;
  lng: string | null;
};
export type Address = {
  id: string;
  address_line: string;
  city: string;
  is_default: boolean;
  lat: string | null;
  lng: string | null;
};
export type Dish = {
  id?: string;
  dish_id?: string;
  name: string;
  price_paise: number;
  restaurant_id: string;
  restaurant?: string;
  cuisine?: string;
  veg_type: string;
  spice_level: number;
  allergens: string[] | null;
  jain_friendly: boolean;
  eta_minutes: number | null;
  rating: number;
  is_open?: boolean;
  available?: boolean;
  eligible?: boolean;
};
export type Venue = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  open_hours: string;
  price_band: number;
  is_open: boolean;
  matching_dishes: Dish[];
  min_price_paise?: number | null;
  min_eta_minutes?: number | null;
  distance_km?: number;
};
export type Cart = {
  cart_id: string | null;
  items: {
    id: string;
    dish_id: string;
    name: string;
    quantity: number;
    unit_price_paise: number;
    line_total_paise: number;
    allergens: string[] | null;
  }[];
  cart_version: number;
  restaurant: { id: string; name: string } | null;
  total_paise: number;
  subtotal_paise: number;
  fees_paise: number;
  eta_minutes: number | null;
  profile_budget_paise: number | null;
  order_budget_paise: number | null;
  warnings: string[];
  violations: string[];
};
export const money = (n: number) => rupees(n).replace(/\.00$/, "");
export const quantity = (cart?: Cart) =>
  cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;

const errors: Record<string, string> = {
  RESTAURANT_CONFLICT:
    "Your cart is from another restaurant. Review it before switching.",
  RESTAURANT_CLOSED: "This kitchen is closed right now.",
  BUDGET_EXCEEDED: "This would exceed your spending limit, including fees.",
  DEFAULT_BUDGET_APPROVAL_REQUIRED:
    "This exceeds your usual budget. Update your preferences or choose a cheaper option.",
  DIET_VIOLATION: "This dish conflicts with your diet.",
  ALLERGEN_CONFLICT: "This dish contains an excluded allergen.",
  CART_VERSION_CONFLICT:
    "Your cart changed. Check the updated quantities before trying again.",
  LOCATION_REQUIRED: "Choose a delivery address with coordinates first.",
  EMPTY_CART: "Your cart is empty.",
  VALIDATION_ERROR: "Please check the details and try again.",
  UNAUTHORIZED: "Your session expired. Sign in again.",
  NOT_FOUND: "This item is unavailable.",
  RATE_LIMITED: "Too many requests. Please wait a moment.",
  CONFLICT: "This change couldn’t be saved. Check your details or active cart.",
  BACKEND_STARTING:
    "Waking up Twiggy’s server — please wait ~1 min and retry.",
  OFFLINE: "You’re offline. Check your connection and retry.",
};
export class Problem extends Error {
  constructor(
    public code: string,
    message?: string,
  ) {
    super(
      message ||
        errors[code] ||
        "Couldn’t reach Twiggy. Check your connection and retry.",
    );
  }
}
export async function send(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
) {
  const res = await fetch("/api/" + path, {
    method,
    cache: "no-store",
    signal:
      signal ?? AbortSignal.timeout(
        path === "guest" || path === "session" ? 95000 :
          path.startsWith("chat") ? 72000 : 16000,
      ),
    headers: {
      "X-Twiggy": "web",
      "Content-Type": "application/json",
      ...(path === "chat/stream" ? { Accept: "text/event-stream" } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    if (res.status === 401 && !path.startsWith("auth/"))
      window.dispatchEvent(new Event("twiggy-expired"));
    const rawCode =
      typeof data?.error?.code === "string" ? data.error.code : undefined;
    const code =
      ((path === "guest" || path === "session") &&
        (res.status === 502 || res.status === 504)) ||
      (res.status === 503 &&
        (!rawCode || rawCode === "UNAVAILABLE" || rawCode === "BACKEND_STARTING"))
        ? "BACKEND_STARTING"
        : (rawCode ?? "NETWORK");
    throw new Problem(
      code,
      path === "auth/login" && res.status === 401
        ? "Check your email and password."
        : path === "auth/signup" && res.status === 409
          ? "This email already has an account. Try signing in."
          : undefined,
    );
  }
  if (path === "session" && !res.headers.get("content-type")?.includes("application/json"))
    throw new Problem("BACKEND_STARTING");
  return res;
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const res = await send(path, method, body, signal);
  return res.status === 204 ? (undefined as T) : res.json();
}
export const explain = (e: unknown) =>
  e instanceof Problem
    ? e.message
    : typeof navigator !== "undefined" && !navigator.onLine
      ? errors.OFFLINE
      : "Couldn’t reach Twiggy. Check your connection and try again.";
