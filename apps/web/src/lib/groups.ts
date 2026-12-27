import { readEvents } from "./events";
import { api, send } from "./shop";
import type { Challenge, Result } from "@/app/checkout/api";
export type PlaceResult = Challenge | Result;
export type GroupRestaurant = { id: string; name: string };

export type GroupRole = "host" | "participant";
export type GroupStatus = "open" | "locked" | "ordered" | "closed";

export type GroupMember = {
  member_id: string;
  user_id: string;
  display_name: string;
  role: GroupRole;
  is_me: boolean;
  item_count: number;
  subtotal_paise: number;
  subtotal: string;
  all_items_compatible: boolean;
};

export type GroupItem = {
  id: string;
  dish_id: string;
  name: string;
  quantity: number;
  unit_price_paise: number;
  line_total_paise: number;
  prep_minutes: number;
  allergens: string[] | null;
  owner_member_id: string;
  owner_user_id: string;
  owner_name: string;
  is_mine: boolean;
};

export type GroupInvite = {
  invite_id: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  max_uses: number | null;
  use_count: number;
  active: boolean;
};

export type GroupInviteCreated = GroupInvite & { token: string };

export type SharedSafety = {
  verified_for_all_members: boolean;
  note: string;
  shared_diet: string | null;
  shared_allergens: string[];
};

export type GroupSummary = {
  group_id: string;
  title: string;
  status: GroupStatus;
  role: GroupRole;
  version: number;
  restaurant: GroupRestaurant | null;
  member_count: number;
  total_paise: number;
  total: string;
  placed_order_id: string | null;
  created_at: string;
};

export type GroupView = {
  group_id: string;
  title: string;
  city: string;
  status: GroupStatus;
  role: GroupRole;
  version: number;
  restaurant: GroupRestaurant | null;
  members: GroupMember[];
  items: GroupItem[];
  subtotal_paise: number;
  fees_paise: number;
  total_paise: number;
  subtotal: string;
  fees: string;
  total: string;
  order_budget_paise: number | null;
  eta_minutes: number | null;
  required_approvals: number;
  shared_safety: SharedSafety;
  violations: string[];
  has_active_confirmation: boolean;
  confirmation_expires_at: string | null;
  placed_order_id: string | null;
  locked_at: string | null;
  closed_at: string | null;
  invites: GroupInvite[];
};

export type GroupPreview = {
  group_id: string;
  group_version: number;
  restaurant: { id: string; name: string };
  items: GroupItem[];
  members: GroupMember[];
  subtotal_paise: number;
  fees_paise: number;
  total_paise: number;
  delivery_address: {
    id: string;
    address_line: string;
    city: string;
    lat: string;
    lng: string;
  };
  eta_minutes: number;
  requires_additional_confirmation: boolean;
  shared_safety: SharedSafety;
  warnings: string[];
  confirmation_id: string;
  expires_at: string;
  estimated_delivery_time: string;
};

export const listGroups = () => api<GroupSummary[]>("groups");
export const getGroup = (id: string) => api<GroupView>(`groups/${id}`);
export const createGroup = (body: {
  title: string;
  shared_diet?: string | null;
  shared_allergens?: string[];
  order_budget?: number | null;
}) => send("groups", "POST", body).then((r) => r.json() as Promise<GroupView>);

export const updateGroup = (
  id: string,
  body: {
    title?: string;
    shared_diet?: string | null;
    shared_allergens?: string[];
    order_budget?: number | null;
    expected_version?: number;
  },
) =>
  send(`groups/${id}`, "PATCH", body).then(
    (r) => r.json() as Promise<GroupView>,
  );

export const selectGroupRestaurant = (
  id: string,
  restaurant_id: string,
  clear_items = false,
  expected_version?: number,
) =>
  send(`groups/${id}/restaurant`, "PUT", {
    restaurant_id,
    clear_items,
    expected_version,
  }).then((r) => r.json() as Promise<GroupView>);

export const createGroupInvite = (
  id: string,
  expires_in_seconds = 3600,
  max_uses?: number | null,
) =>
  send(`groups/${id}/invites`, "POST", {
    expires_in_seconds,
    max_uses: max_uses ?? null,
  }).then((r) => r.json() as Promise<GroupInviteCreated>);

export const revokeGroupInvite = (id: string, inviteId: string) =>
  send(`groups/${id}/invites/${inviteId}`, "DELETE").then(
    (r) => r.json() as Promise<GroupView>,
  );

export const joinGroup = (token: string) =>
  send("groups/join", "POST", { token }).then(
    (r) => r.json() as Promise<GroupView>,
  );

export const removeGroupMember = (id: string, memberId: string) =>
  send(`groups/${id}/members/${memberId}`, "DELETE").then(
    (r) => r.json() as Promise<GroupView>,
  );

export const addGroupItem = (
  id: string,
  dish_id: string,
  quantity = 1,
  expected_version?: number,
) =>
  send(`groups/${id}/items`, "POST", {
    dish_id,
    quantity,
    expected_version,
  }).then((r) => r.json() as Promise<GroupView>);

export const updateGroupItem = (
  id: string,
  itemId: string,
  quantity: number,
  expected_version?: number,
) =>
  send(`groups/${id}/items/${itemId}`, "PATCH", {
    quantity,
    expected_version,
  }).then((r) => r.json() as Promise<GroupView>);

export const removeGroupItem = (
  id: string,
  itemId: string,
  expected_version?: number,
) =>
  send(
    `groups/${id}/items/${itemId}` +
      (expected_version ? `?expected_version=${expected_version}` : ""),
    "DELETE",
  ).then((r) => r.json() as Promise<GroupView>);

export const lockGroup = (id: string, expected_version?: number) =>
  send(`groups/${id}/lock`, "POST", { expected_version }).then(
    (r) => r.json() as Promise<GroupView>,
  );

export const unlockGroup = (id: string, expected_version?: number) =>
  send(`groups/${id}/unlock`, "POST", { expected_version }).then(
    (r) => r.json() as Promise<GroupView>,
  );

export const closeGroup = (id: string) =>
  send(`groups/${id}/close`, "POST").then(
    (r) => r.json() as Promise<GroupView>,
  );

export const previewGroup = (id: string, expected_version?: number) =>
  send(`groups/${id}/preview`, "POST", { expected_version }).then(
    (r) => r.json() as Promise<GroupPreview>,
  );

export const placeGroup = (
  id: string,
  body: {
    confirmation_id: string;
    action: "approve" | "decline";
    challenge_id?: string;
    approved_total_paise?: number;
  },
  idempotencyKey?: string,
) =>
  fetch(`/api/groups/${id}/place`, {
    method: "POST",
    cache: "no-store",
    signal: AbortSignal.timeout(16000),
    headers: {
      "X-Twiggy": "web",
      "Content-Type": "application/json",
      ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
    },
    body: JSON.stringify(body),
  }).then(async (r) => {
    if (!r.ok) {
      const data = await r.json().catch(() => null);
      if (r.status === 401)
        window.dispatchEvent(new Event("twiggy-expired"));
      const { Problem } = await import("./shop");
      throw new Problem(data?.error?.code ?? "NETWORK");
    }
    return r.json() as Promise<PlaceResult>;
  });

export async function subscribeGroup(
  id: string,
  signal: AbortSignal,
  onSnapshot: (view: GroupView) => void,
) {
  const response = await fetch(`/api/groups/${id}/events`, {
    headers: { "X-Twiggy": "web", Accept: "text/event-stream" },
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw new Error("Stream unavailable");
  for await (const frame of readEvents(response)) {
    if (frame.event === "snapshot" && frame.data) {
      onSnapshot(JSON.parse(frame.data) as GroupView);
    }
  }
}

export function extractInviteToken(input: string): string {
  const trimmed = input.trim();
  try {
    const url = new URL(trimmed);
    const hashParam = new URLSearchParams(url.hash.slice(1)).get("token");
    if (hashParam) return hashParam.trim();
    const param = url.searchParams.get("token");
    if (param) return param.trim();
  } catch {
    /* Raw token */
  }
  return trimmed;
}
