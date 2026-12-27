"use client";

import { use, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Lock,
  Minus,
  Plus,
  ShieldAlert,
  ShieldCheck,
  Store,
  Trash2,
  Unlock,
  UserMinus,
  Users,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { CopyButton, Diet, Notice, Skeleton, SpiceMeter } from "@/components/common";
import { useShop } from "@/app/providers";
import { api, diets, type Dish, explain, money, type Venue } from "@/lib/shop";
import { rupees } from "@/app/checkout/api";
import {
  addGroupItem,
  closeGroup,
  createGroupInvite,
  getGroup,
  type GroupPreview,
  type GroupView,
  lockGroup,
  placeGroup,
  previewGroup,
  removeGroupItem,
  removeGroupMember,
  revokeGroupInvite,
  selectGroupRestaurant,
  subscribeGroup,
  unlockGroup,
  updateGroup,
  updateGroupItem,
} from "@/lib/groups";
import { allergens } from "@/lib/shop";

type VenueSearch = { restaurants: (Venue & { matching_dishes?: Dish[] })[] };
type MenuResponse = { restaurant: Venue; dishes: Dish[] };

export default function GroupDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const { profile, error: shopError } = useShop();
  const [group, setGroup] = useState<GroupView | null>(null);
  const [loading, setLoading] = useState(true);
  const [issue, setIssue] = useState("");
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [inviteLink, setInviteLink] = useState("");
  const [inviteMinutes, setInviteMinutes] = useState(60);
  const [clearOnSwitch, setClearOnSwitch] = useState(false);
  const [preview, setPreview] = useState<GroupPreview | null>(null);
  const [challenge, setChallenge] = useState<{
    challenge_id: string;
    total_paise: number;
    expires_at: string;
  } | null>(null);
  const [confirmAmount, setConfirmAmount] = useState("");
  const [dishQuery, setDishQuery] = useState("");
  const [editingRules, setEditingRules] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editDiet, setEditDiet] = useState("");
  const [editAllergens, setEditAllergens] = useState<string[]>([]);
  const [editBudget, setEditBudget] = useState("");
  const attemptKeys = useRef<{ stage1: string; stage2: string }>({
    stage1: "",
    stage2: "",
  });
  const displayName = (name: string) =>
    name === "Evaluation user" ? "Guest diner" : name;

  useEffect(() => {
    if (!profile) return;
    let active = true;
    const controller = new AbortController();
    getGroup(id)
      .then((view) => {
        if (active) {
          setGroup(view);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (active) {
          setIssue(explain(err));
          setLoading(false);
        }
      });

    async function listen() {
      while (active && !controller.signal.aborted) {
        try {
          setLive(true);
          await subscribeGroup(id, controller.signal, (view) => {
            if (!active) return;
            setGroup(view);
            setPreview((current) =>
              current && current.group_version !== view.version ? null : current,
            );
            if (view.status !== "locked") {
              setPreview(null);
              setChallenge(null);
            }
          });
        } catch {
          setLive(false);
        }
        if (!active || controller.signal.aborted) break;
        await new Promise((resolve) => setTimeout(resolve, 2000));
      }
      setLive(false);
    }
    void listen();
    return () => {
      active = false;
      controller.abort();
    };
  }, [id, profile]);

  const restaurants = useQuery({
    queryKey: ["group-venues", group?.city],
    queryFn: () =>
      api<VenueSearch>("restaurants?open_now=true&page_size=30"),
    enabled: !!group && group.role === "host" && group.status === "open",
  });

  const menu = useQuery({
    queryKey: ["group-menu", group?.restaurant?.id, dishQuery],
    queryFn: () =>
      api<MenuResponse>(
        `restaurants/${group!.restaurant!.id}/menu` +
          (dishQuery.trim()
            ? `?dish_name=${encodeURIComponent(dishQuery.trim())}`
            : ""),
      ),
    enabled: !!group?.restaurant?.id && group.status === "open",
  });

  if (!profile) {
    return (
      <main className="narrow">
        {shopError ? <Notice>{shopError}</Notice> : <Skeleton n={2} />}
      </main>
    );
  }
  if (loading) {
    return (
      <main className="wrap py-8">
        <Skeleton n={3} />
      </main>
    );
  }
  if (!group) {
    return (
      <main className="narrow py-8 space-y-4">
        <Notice>{issue || "Group order not found."}</Notice>
        <Link href="/groups" className="text-link">
          Back to Group orders
        </Link>
      </main>
    );
  }

  const isHost = group.role === "host";
  const isOpen = group.status === "open";
  const isLocked = group.status === "locked";

  async function act(fn: () => Promise<GroupView>) {
    setBusy(true);
    setIssue("");
    try {
      const updated = await fn();
      setGroup(updated);
      setPreview(null);
      setChallenge(null);
    } catch (err) {
      setIssue(explain(err));
      try {
        setGroup(await getGroup(id));
      } catch {
        /* keep current */
      }
    } finally {
      setBusy(false);
    }
  }

  async function makeInvite() {
    setBusy(true);
    setIssue("");
    try {
      const created = await createGroupInvite(id, inviteMinutes * 60);
      const url = `${window.location.origin}/groups/join#token=${encodeURIComponent(created.token)}`;
      setInviteLink(url);
      setGroup(await getGroup(id));
    } catch (err) {
      setIssue(explain(err));
    } finally {
      setBusy(false);
    }
  }

  async function requestPreview() {
    setBusy(true);
    setIssue("");
    setChallenge(null);
    attemptKeys.current = {
      stage1: crypto.randomUUID(),
      stage2: crypto.randomUUID(),
    };
    try {
      setPreview(await previewGroup(id, group!.version));
    } catch (err) {
      setIssue(explain(err));
    } finally {
      setBusy(false);
    }
  }

  function openRuleEditor() {
    if (!group) return;
    setEditTitle(group.title);
    setEditDiet(group.shared_safety.shared_diet ?? "");
    setEditAllergens(group.shared_safety.shared_allergens);
    setEditBudget(
      group.order_budget_paise !== null
        ? String(Math.round(group.order_budget_paise / 100))
        : "",
    );
    setEditingRules(true);
  }

  async function saveRules(e: React.FormEvent) {
    e.preventDefault();
    if (!group) return;
    const trimmed = editBudget.trim();
    const parsedBudget = trimmed ? Number(trimmed) : null;
    if (
      parsedBudget !== null &&
      (!Number.isInteger(parsedBudget) || parsedBudget < 0)
    ) {
      setIssue("Enter a whole-rupee group budget.");
      return;
    }
    await act(async () => {
      const updated = await updateGroup(id, {
        title: editTitle.trim() || group.title,
        shared_diet: editDiet || null,
        shared_allergens: editAllergens,
        order_budget: parsedBudget,
        expected_version: group.version,
      });
      setEditingRules(false);
      return updated;
    });
  }

  async function submitDecision(action: "approve" | "decline") {
    if (!preview) return;
    setBusy(true);
    setIssue("");
    const idempotencyKey = challenge
      ? attemptKeys.current.stage2
      : attemptKeys.current.stage1;
    try {
      const res = await placeGroup(
        id,
        {
          confirmation_id: preview.confirmation_id,
          action,
          ...(challenge
            ? {
                challenge_id: challenge.challenge_id,
                approved_total_paise: challenge.total_paise,
              }
            : {}),
        },
        idempotencyKey || undefined,
      );
      if (res.status === "additional_confirmation_required") {
        setChallenge({
          challenge_id: res.challenge_id,
          total_paise: res.total_paise,
          expires_at: res.expires_at,
        });
        setConfirmAmount("");
      } else if (res.status === "declined") {
        setPreview(null);
        setChallenge(null);
        setGroup(await getGroup(id));
      } else {
        setPreview(null);
        setChallenge(null);
        setGroup(await getGroup(id));
      }
    } catch (err) {
      setIssue(explain(err));
      setPreview(null);
      setChallenge(null);
      try {
        setGroup(await getGroup(id));
      } catch {
        /* ignore */
      }
    } finally {
      setBusy(false);
    }
  }

  const expectedAmountString = challenge
    ? rupees(challenge.total_paise, false)
    : "";
  const secondReady =
    challenge &&
    confirmAmount.replace(/[₹,\s]/g, "") === expectedAmountString;

  return (
    <main className="wrap py-8 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <Link href="/groups" className="text-link text-sm">
            ← Group orders
          </Link>
          <h1 className="flex flex-wrap items-center gap-2 text-3xl font-extrabold">
            <Users size={26} /> {group.title}
          </h1>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="rounded-full border border-[#f3c4a4] bg-[#fff2e6] px-2.5 py-0.5 text-xs font-bold uppercase text-[#b43608]">
              {group.role}
            </span>
            <span className="rounded-full border border-[#e7dfd4] bg-[#f3ece2] px-2.5 py-0.5 text-xs font-bold uppercase text-[#4d433b]">
              {group.status}
            </span>
            <span className="muted tabular-nums">
              {group.city} · v{group.version} · {live ? "Live sync on" : "Reconnecting…"}
            </span>
          </div>
        </div>
        {isHost && group.status !== "ordered" && group.status !== "closed" && (
          <div className="flex flex-wrap gap-2">
            {isOpen ? (
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => act(() => lockGroup(id, group.version))}
              >
                <Lock size={16} /> Lock cart
              </Button>
            ) : (
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => act(() => unlockGroup(id, group.version))}
              >
                <Unlock size={16} /> Unlock cart
              </Button>
            )}
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => {
                if (
                  window.confirm(
                    "Close this group order? All active invite links will be revoked.",
                  )
                )
                  void act(() => closeGroup(id));
              }}
            >
              <XCircle size={16} /> Close group
            </Button>
          </div>
        )}
      </div>

      {issue && <Notice>{issue}</Notice>}

      <section
        className="block-card space-y-3"
        aria-label="Safety status"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            {group.shared_safety.verified_for_all_members ? (
              <ShieldCheck size={22} className="shrink-0 text-[#146331]" />
            ) : (
              <ShieldAlert size={22} className="shrink-0 text-[#b45309]" />
            )}
            <div className="space-y-1 text-sm">
              <p className="font-semibold">{group.shared_safety.note}</p>
              <p className="muted">
                {group.shared_safety.shared_diet
                  ? `Shared diet: ${diets[group.shared_safety.shared_diet] ?? group.shared_safety.shared_diet}. `
                  : ""}
                {group.shared_safety.shared_allergens.length
                  ? `Shared exclusions: ${group.shared_safety.shared_allergens.map((a) => a.replaceAll("_", " ")).join(", ")}. `
                  : ""}
                {group.order_budget_paise !== null
                  ? `Combined budget cap: ${money(group.order_budget_paise)}.`
                  : ""}
              </p>
            </div>
          </div>
          {isHost && isOpen && !editingRules && (
            <Button
              variant="outline"
              className="min-h-8 px-3 text-xs"
              disabled={busy}
              onClick={openRuleEditor}
            >
              Edit rules
            </Button>
          )}
        </div>
        {isHost && isOpen && editingRules && (
          <form onSubmit={saveRules} className="space-y-3 border-t border-[#e7dfd4] pt-3 text-sm">
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="block space-y-1">
                <span className="text-xs font-semibold">Group name</span>
                <input
                  id="edit-group-title"
                  name="title"
                  className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-1.5 focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                  maxLength={120}
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                />
              </label>
              <label className="block space-y-1">
                <span className="text-xs font-semibold">Shared diet</span>
                <select
                  id="edit-group-diet"
                  name="shared_diet"
                  className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-1.5 focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                  value={editDiet}
                  onChange={(e) => setEditDiet(e.target.value)}
                >
                  <option value="">Each member’s own diet</option>
                  {Object.entries(diets).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1">
                <span className="text-xs font-semibold">Combined budget ₹</span>
                <input
                  id="edit-group-budget"
                  name="order_budget"
                  type="number"
                  min={0}
                  step={1}
                  inputMode="numeric"
                  className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-1.5 focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                  placeholder="Optional"
                  value={editBudget}
                  onChange={(e) => setEditBudget(e.target.value)}
                />
              </label>
            </div>
            <fieldset className="space-y-1">
              <legend className="text-xs font-semibold">Shared allergen exclusions</legend>
              <div className="flex flex-wrap gap-2">
                {allergens.map((tag) => (
                  <label
                    key={tag}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[#d9cfc2] bg-[#fffdfb] px-2.5 py-1 text-xs capitalize has-[:checked]:border-[#f0a777] has-[:checked]:bg-[#fff2e6] has-[:checked]:text-[#b43608]"
                  >
                    <input
                      type="checkbox"
                      checked={editAllergens.includes(tag)}
                      onChange={() =>
                        setEditAllergens((cur) =>
                          cur.includes(tag)
                            ? cur.filter((item) => item !== tag)
                            : [...cur, tag],
                        )
                      }
                    />
                    {tag.replaceAll("_", " ")}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" className="min-h-8 px-3 text-xs" disabled={busy}>
                Save rules
              </Button>
              <Button
                type="button"
                variant="outline"
                className="min-h-8 px-3 text-xs"
                onClick={() => setEditingRules(false)}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}
      </section>

      {group.status === "ordered" && group.placed_order_id && (
        <section className="block-card flex flex-wrap items-center justify-between gap-4 border-[#bfe6cd] bg-[#f3fbf6]">
          <div>
            <h2 className="text-xl font-bold">Group order placed</h2>
            <p className="muted text-sm">
              Total payable: {money(group.total_paise)}. Track live delivery
              progress below.
            </p>
          </div>
          <Link
            href={`/orders/${group.placed_order_id}`}
            className="text-link font-bold"
          >
            Track order →
          </Link>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <section className="block-card space-y-3">
            <h2 className="flex items-center gap-2 text-lg font-bold">
              <Store size={19} /> Restaurant
            </h2>
            {group.restaurant ? (
              <p className="font-semibold">
                {group.restaurant.name} ({group.restaurant.id})
              </p>
            ) : (
              <p className="muted text-sm">
                {group.status === "closed"
                  ? "Group order is closed. No restaurant was selected."
                  : isHost
                    ? "Choose a restaurant so participants can add their dishes."
                    : "Waiting for the host to select a restaurant."}
              </p>
            )}
            {isHost && isOpen && (
              <div className="space-y-2">
                {restaurants.error && (
                  <Notice retry={() => void restaurants.refetch()}>
                    Unable to load open restaurants right now.
                  </Notice>
                )}
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    id="group-restaurant-select"
                    name="restaurant_id"
                    aria-label="Choose restaurant"
                    className="min-h-10 rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-2 text-sm focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                    value={group.restaurant?.id ?? ""}
                    disabled={busy}
                    onChange={(e) => {
                      const venueId = e.target.value;
                      if (venueId)
                        void act(() =>
                          selectGroupRestaurant(
                            id,
                            venueId,
                            clearOnSwitch,
                            group.version,
                          ),
                        );
                    }}
                  >
                    <option value="">Select restaurant…</option>
                    {restaurants.data?.restaurants.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} · {r.cuisine}
                      </option>
                    ))}
                  </select>
                  {!!group.items.length && (
                    <label className="inline-flex items-center gap-1.5 text-xs">
                      <input
                        type="checkbox"
                        checked={clearOnSwitch}
                        onChange={(e) => setClearOnSwitch(e.target.checked)}
                      />
                      Clear existing items if switching
                    </label>
                  )}
                </div>
              </div>
            )}
          </section>

          <section className="block-card space-y-4">
            <h2 className="text-lg font-bold">Shared cart</h2>
            {!group.items.length ? (
              <p className="muted text-sm">No items in the group cart yet.</p>
            ) : (
              <ul className="space-y-3">
                {group.items.map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e7dfd4] bg-[#faf7f2] p-3.5"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong>{item.name}</strong>
                        <span className="rounded-full border border-[#f3c4a4] bg-[#fff2e6] px-2 py-0.5 text-xs font-bold text-[#b43608]">
                          {item.is_mine ? "You" : displayName(item.owner_name)}
                        </span>
                      </div>
                      <p className="muted text-xs tabular-nums">
                        {money(item.unit_price_paise)} each ·{" "}
                        {item.allergens?.length
                          ? `Contains ${item.allergens.map((a) => a.replaceAll("_", " ")).join(", ")}`
                          : item.allergens
                            ? "No declared allergens"
                            : "Allergen metadata incomplete"}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {item.is_mine && isOpen ? (
                        <>
                          <Button
                            variant="outline"
                            className="min-h-8 px-2.5 text-xs"
                            aria-label={`Decrease ${item.name}`}
                            disabled={busy}
                            onClick={() =>
                              item.quantity <= 1
                                ? void act(() =>
                                    removeGroupItem(id, item.id, group.version),
                                  )
                                : void act(() =>
                                    updateGroupItem(
                                      id,
                                      item.id,
                                      item.quantity - 1,
                                      group.version,
                                    ),
                                  )
                            }
                          >
                            <Minus size={14} />
                          </Button>
                          <span className="min-w-6 text-center font-bold">
                            {item.quantity}
                          </span>
                          <Button
                            variant="outline"
                            className="min-h-8 px-2.5 text-xs"
                            aria-label={`Increase ${item.name}`}
                            disabled={busy}
                            onClick={() =>
                              void act(() =>
                                updateGroupItem(
                                  id,
                                  item.id,
                                  item.quantity + 1,
                                  group.version,
                                ),
                              )
                            }
                          >
                            <Plus size={14} />
                          </Button>
                          <Button
                            variant="outline"
                            className="min-h-8 px-2.5 text-xs"
                            aria-label={`Remove ${item.name}`}
                            disabled={busy}
                            onClick={() =>
                              void act(() =>
                                removeGroupItem(id, item.id, group.version),
                              )
                            }
                          >
                            <Trash2 size={14} />
                          </Button>
                        </>
                      ) : (
                        <span className="text-sm font-semibold">
                          × {item.quantity}
                        </span>
                      )}
                      <strong className="min-w-20 text-right">
                        {money(item.line_total_paise)}
                      </strong>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {isOpen && group.restaurant && (
            <section className="block-card space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-bold">Add your items</h2>
                <input
                  id="group-menu-search"
                  name="dish_name"
                  className="min-h-10 rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-1.5 text-sm focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                  placeholder="Search menu…"
                  value={dishQuery}
                  onChange={(e) => setDishQuery(e.target.value)}
                />
              </div>
              {menu.isPending ? (
                <Skeleton n={2} />
              ) : menu.error ? (
                <Notice>Menu unavailable right now.</Notice>
              ) : !menu.data?.dishes.length ? (
                <p className="muted text-sm">
                  No eligible dishes match your dietary filters on this menu.
                </p>
              ) : (
                <ul className="grid gap-3 sm:grid-cols-2">
                  {menu.data.dishes.slice(0, 12).map((dish) => {
                    const dishId = dish.dish_id ?? dish.id ?? "";
                    return (
                      <li
                        key={dishId}
                        className="flex flex-col justify-between gap-3 rounded-2xl border border-[#e7dfd4] bg-[#faf7f2] p-3.5"
                      >
                        <div>
                          <strong className="block">{dish.name}</strong>
                          <Diet dish={dish} />
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            <SpiceMeter level={dish.spice_level} />
                            {!!dish.allergens?.length && (
                              <span className="allergen-note has-allergen">
                                Contains{" "}
                                {dish.allergens
                                  .map((a) => a.replaceAll("_", " "))
                                  .join(", ")}
                              </span>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center justify-between">
                          <strong className="tabular-nums">{money(dish.price_paise)}</strong>
                          <Button
                            className="min-h-9 px-3 text-xs"
                            disabled={busy || !dishId}
                            onClick={() =>
                              void act(() =>
                                addGroupItem(id, dishId, 1, group.version),
                              )
                            }
                          >
                            Add <Plus size={14} />
                          </Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          )}
        </div>

        <aside className="space-y-6">
          <section className="block-card space-y-3">
            <h2 className="text-lg font-bold">Participant totals</h2>
            <ul className="space-y-2">
              {group.members.map((m) => (
                <li
                  key={m.member_id}
                  className="flex items-center justify-between gap-2 text-sm"
                >
                  <div className="min-w-0">
                    <strong>
                      {displayName(m.display_name)}
                      {m.is_me ? " (You)" : ""}
                    </strong>
                    <span className="muted ml-1 text-xs uppercase">
                      {m.role}
                    </span>
                    <div className="muted text-xs">
                      {m.item_count} {m.item_count === 1 ? "item" : "items"} ·{" "}
                      {m.all_items_compatible
                        ? "Compatible with group"
                        : "Check shared items"}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <strong>{money(m.subtotal_paise)}</strong>
                    {isHost &&
                      m.role !== "host" &&
                      group.status !== "ordered" &&
                      group.status !== "closed" && (
                        <Button
                          variant="outline"
                          className="min-h-8 px-2.5 text-xs"
                          aria-label={`Remove ${m.display_name}`}
                          disabled={busy}
                          onClick={() =>
                            void act(() => removeGroupMember(id, m.member_id))
                          }
                        >
                          <UserMinus size={14} />
                        </Button>
                      )}
                  </div>
                </li>
              ))}
            </ul>
            <hr className="border-dashed border-[#cfc5b8]" />
            <dl className="space-y-1.5 text-sm tabular-nums">
              <div className="flex justify-between">
                <dt className="muted">Subtotal</dt>
                <dd>{money(group.subtotal_paise)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="muted">Delivery fee</dt>
                <dd>{money(group.fees_paise)}</dd>
              </div>
              <div className="flex justify-between text-base font-extrabold">
                <dt>Combined payable</dt>
                <dd>{money(group.total_paise)}</dd>
              </div>
              {group.eta_minutes !== null && (
                <div className="flex justify-between">
                  <dt className="muted">Estimated delivery</dt>
                  <dd>{group.eta_minutes} min</dd>
                </div>
              )}
            </dl>
            {group.required_approvals === 2 && (
              <p className="muted text-xs">
                Above ₹2,000 the host must complete a second confirmation step.
              </p>
            )}
          </section>

          {isHost && isOpen && (
            <section className="block-card space-y-3">
              <h2 className="text-lg font-bold">Invite participants</h2>
              <div className="flex items-center gap-2">
                <label className="text-xs font-semibold">
                  Expires in
                  <select
                    id="group-invite-expiry"
                    name="expires_in"
                    className="ml-2 min-h-9 rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-2.5 py-1 focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                    value={inviteMinutes}
                    onChange={(e) => setInviteMinutes(Number(e.target.value))}
                  >
                    <option value={15}>15 min</option>
                    <option value={60}>1 hour</option>
                    <option value={240}>4 hours</option>
                    <option value={1440}>24 hours</option>
                  </select>
                </label>
                <Button className="min-h-8 px-2.5 text-xs" disabled={busy} onClick={makeInvite}>
                  Create link
                </Button>
              </div>
              {inviteLink && (
                <div className="space-y-2 rounded-xl border border-dashed border-[#f0c09a] bg-[#fff8f0] p-3 text-xs">
                  <p className="break-all font-mono">{inviteLink}</p>
                  <CopyButton
                    value={inviteLink}
                    label="Copy link"
                    copiedLabel="Copied link!"
                    className="min-h-8 px-2.5 text-xs"
                  />
                </div>
              )}
              {!!group.invites.length && (
                <ul className="space-y-2 text-xs">
                  {group.invites.map((inv) => (
                    <li
                      key={inv.invite_id}
                      className="flex items-center justify-between gap-2"
                    >
                      <span>
                        {inv.active ? "Active" : inv.revoked_at ? "Revoked" : "Expired"} ·{" "}
                        {inv.use_count}
                        {inv.max_uses ? `/${inv.max_uses}` : ""} uses
                      </span>
                      {inv.active && (
                        <Button
                          className="min-h-8 px-2.5 text-xs"
                          variant="outline"
                          disabled={busy}
                          onClick={() =>
                            void act(() => revokeGroupInvite(id, inv.invite_id))
                          }
                        >
                          Revoke
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {isHost && isLocked && (
            <section className="block-card space-y-3">
              <h2 className="text-lg font-bold">Host checkout</h2>
              {!preview ? (
                <>
                  <p className="muted text-sm">
                    Cart is locked. Preview to revalidate every member’s
                    restrictions, prices, and availability before confirming.
                  </p>
                  <Button
                    disabled={busy || !group.items.length}
                    onClick={requestPreview}
                  >
                    Preview group order
                  </Button>
                </>
              ) : challenge ? (
                <div className="space-y-3">
                  <Notice>
                    Second approval required above ₹2,000. Re-enter the exact
                    total ({rupees(challenge.total_paise, false)}) to place this
                    synthetic order.
                  </Notice>
                  <input
                    id="group-confirm-total"
                    name="approved_total"
                    aria-label="Confirm exact total in rupees"
                    className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-2 focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                    placeholder={rupees(challenge.total_paise, false)}
                    value={confirmAmount}
                    onChange={(e) => setConfirmAmount(e.target.value)}
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() => void submitDecision("decline")}
                    >
                      Decline
                    </Button>
                    <Button
                      disabled={busy || !secondReady}
                      onClick={() => void submitDecision("approve")}
                    >
                      Confirm again · {money(challenge.total_paise)}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="space-y-3 text-sm">
                  <p>
                    Deliver to{" "}
                    <strong>
                      {preview.delivery_address.address_line},{" "}
                      {preview.delivery_address.city}
                    </strong>
                  </p>
                  <p>
                    Total: <strong>{money(preview.total_paise)}</strong> · ETA{" "}
                    {preview.eta_minutes} min
                  </p>
                  {preview.warnings.map((w) => (
                    <Notice key={w}>{w}</Notice>
                  ))}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() => void submitDecision("decline")}
                    >
                      Decline
                    </Button>
                    <Button
                      disabled={busy}
                      onClick={() => void submitDecision("approve")}
                    >
                      Confirm order · {money(preview.total_paise)}
                    </Button>
                  </div>
                </div>
              )}
            </section>
          )}
        </aside>
      </div>
    </main>
  );
}
