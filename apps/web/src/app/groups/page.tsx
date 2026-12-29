"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Users, Plus, Link2, ArrowRight, ShieldCheck, Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/common";
import { useShop } from "@/app/providers";
import { allergens, diets, explain, money } from "@/lib/shop";
import {
  createGroup,
  extractInviteToken,
  joinGroup,
  listGroups,
} from "@/lib/groups";

export default function GroupsPage() {
  const { profile, error } = useShop();
  const router = useRouter();
  const db = useQueryClient();

  const groups = useQuery({
    queryKey: ["groups", profile?.id],
    queryFn: listGroups,
    enabled: !!profile,
  });

  const [title, setTitle] = useState("");
  const [sharedDiet, setSharedDiet] = useState("");
  const [sharedAllergens, setSharedAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("");
  const [inviteInput, setInviteInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");

  if (!profile) {
    return (
      <main className="narrow">
        {error ? (
          <Notice>{error}</Notice>
        ) : (
          <Skeleton n={2} />
        )}
      </main>
    );
  }

  function toggleAllergen(tag: string) {
    setSharedAllergens((current) =>
      current.includes(tag)
        ? current.filter((item) => item !== tag)
        : [...current, tag],
    );
  }

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setIssue("");
    try {
      const parsedBudget = budget.trim() ? Number(budget.trim()) : null;
      if (
        parsedBudget !== null &&
        (!Number.isInteger(parsedBudget) || parsedBudget < 0)
      ) {
        setIssue("Enter a whole-rupee group budget.");
        setBusy(false);
        return;
      }
      const created = await createGroup({
        title: title.trim() || "Group order",
        shared_diet: sharedDiet || null,
        shared_allergens: sharedAllergens,
        order_budget: parsedBudget,
      });
      await db.invalidateQueries({ queryKey: ["groups"] });
      router.push(`/groups/${created.group_id}`);
    } catch (err) {
      setIssue(explain(err));
      setBusy(false);
    }
  }

  async function onJoin(e: React.FormEvent) {
    e.preventDefault();
    const token = extractInviteToken(inviteInput);
    if (!token) {
      setIssue("Paste a valid invitation link or token.");
      return;
    }
    setBusy(true);
    setIssue("");
    try {
      const joined = await joinGroup(token);
      await db.invalidateQueries({ queryKey: ["groups"] });
      router.push(`/groups/${joined.group_id}`);
    } catch (err) {
      setIssue(explain(err));
      setBusy(false);
    }
  }

  return (
    <main className="wrap py-8 space-y-8">
      <section className="rounded-[28px] border border-[#ebd0b6] bg-gradient-to-br from-[#fff7ec] via-[#ffecd8] to-[#ffdfc0] p-6 shadow-[0_14px_36px_rgba(98,40,8,0.08)] sm:p-8">
        <span className="section-eyebrow">Shared dining</span>
        <h1 className="flex items-center gap-2.5 text-3xl font-extrabold tracking-tight">
          <Users size={28} className="text-[#c03808]" /> Group orders
        </h1>
        <p className="mt-1.5 max-w-2xl text-sm text-[#4f3f33]">
          Order together in {profile.city}. Everyone adds their own items; the
          host locks, previews, and confirms checkout.
        </p>
      </section>

      {issue && <Notice>{issue}</Notice>}

      <div className="grid gap-6 md:grid-cols-2">
        <form onSubmit={onCreate} className="block-card space-y-4">
          <h2 className="flex items-center gap-2 text-xl font-bold">
            <Plus size={20} /> Create a group order
          </h2>
          <label className="block space-y-1">
            <span className="text-sm font-semibold">Group name</span>
            <input
              id="group-title"
              name="title"
              className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-2 text-sm focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
              placeholder="Friday team lunch"
              maxLength={120}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <div className="grid gap-3 lg:grid-cols-2">
            <label className="block space-y-1">
              <span className="text-sm font-semibold">
                Shared diet (optional)
              </span>
              <select
                id="group-shared-diet"
                name="shared_diet"
                className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-2 text-sm focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                value={sharedDiet}
                onChange={(e) => setSharedDiet(e.target.value)}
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
              <span className="text-sm font-semibold">
                Combined budget ₹ (optional)
              </span>
              <input
                id="group-budget"
                name="order_budget"
                type="number"
                min={0}
                step={1}
                inputMode="numeric"
                className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-2 text-sm focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                placeholder="e.g. 1500"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
              />
            </label>
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-semibold">
              Shared allergen exclusions (optional)
            </legend>
            <div className="flex flex-wrap gap-2">
              {allergens.map((tag) => (
                <label
                  key={tag}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[#d9cfc2] bg-[#fffdfb] px-3 py-1.5 text-sm capitalize transition has-[:checked]:border-[#f0a777] has-[:checked]:bg-[#fff2e6] has-[:checked]:text-[#b43608]"
                >
                  <input
                    type="checkbox"
                    className="accent-[#d6420c]"
                    checked={sharedAllergens.includes(tag)}
                    onChange={() => toggleAllergen(tag)}
                  />
                  {tag.replaceAll("_", " ")}
                </label>
              ))}
            </div>
          </fieldset>
          <Button type="submit" disabled={busy}>
            Create group cart
          </Button>
        </form>

        <form onSubmit={onJoin} className="block-card flex flex-col gap-4">
          <div className="space-y-4">
            <h2 className="flex items-center gap-2 text-xl font-bold">
              <Link2 size={20} /> Join with an invite
            </h2>
            <p className="muted text-sm">
              Paste the invitation link or token shared by the group host. You
              must be in the same city as the group order.
            </p>
            <label className="block space-y-1">
              <span className="text-sm font-semibold">
                Invitation link or token
              </span>
              <input
                id="group-invite-input"
                name="invite_token"
                className="min-h-10 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 py-2 text-sm focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20"
                placeholder="https://.../groups/join#token=..."
                value={inviteInput}
                onChange={(e) => setInviteInput(e.target.value)}
              />
            </label>
            <Button type="submit" variant="outline" disabled={busy}>
              Join group
            </Button>
          </div>

          <div className="mt-auto space-y-3 rounded-2xl border border-[#e7dfd4] bg-[#faf5ed] p-4 text-sm">
            <h3 className="font-bold text-[#1b1612]">How group orders work</h3>
            <ul className="space-y-2.5 text-[#4f3f33]">
              <li className="flex items-start gap-2.5">
                <Link2
                  size={16}
                  className="mt-0.5 shrink-0 text-[#b43608]"
                  aria-hidden
                />
                <span>
                  <strong className="text-[#1b1612]">One shared link</strong> —
                  invite teammates in the same delivery city to add their dishes.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <ShieldCheck
                  size={16}
                  className="mt-0.5 shrink-0 text-[#b43608]"
                  aria-hidden
                />
                <span>
                  <strong className="text-[#1b1612]">Everyone stays safe</strong>{" "}
                  — each member’s diet and allergen rules are checked together.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <Lock
                  size={16}
                  className="mt-0.5 shrink-0 text-[#b43608]"
                  aria-hidden
                />
                <span>
                  <strong className="text-[#1b1612]">Host checkout</strong> — the
                  host locks the cart, previews the exact total, and confirms.
                </span>
              </li>
            </ul>
          </div>
        </form>
      </div>

      <section className="space-y-3">
        <h2 className="text-xl font-bold">Your groups</h2>
        {groups.isPending ? (
          <Skeleton n={2} />
        ) : groups.error ? (
          <Notice retry={() => void groups.refetch()}>
            Unable to load group orders.
          </Notice>
        ) : !groups.data?.length ? (
          <div className="block-card muted">
            No group orders yet. Create one above or join with an invite link.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {groups.data.map((g) => (
              <Link
                key={g.group_id}
                href={`/groups/${g.group_id}`}
                className="block-card flex items-center justify-between gap-4 transition hover:-translate-y-0.5 hover:border-[#f0ae83]"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="truncate text-lg">{g.title}</strong>
                    <span className="rounded-full border border-[#f3c4a4] bg-[#fff2e6] px-2.5 py-0.5 text-xs font-bold uppercase text-[#b43608]">
                      {g.role}
                    </span>
                    <span className="rounded-full border border-[#e7dfd4] bg-[#f3ece2] px-2.5 py-0.5 text-xs font-bold uppercase text-[#4d433b]">
                      {g.status}
                    </span>
                  </div>
                  <p className="muted text-sm">
                    {g.restaurant ? g.restaurant.name : "No restaurant yet"} ·{" "}
                    {g.member_count}{" "}
                    {g.member_count === 1 ? "member" : "members"} ·{" "}
                    {money(g.total_paise)}
                  </p>
                </div>
                <ArrowRight size={18} />
              </Link>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
