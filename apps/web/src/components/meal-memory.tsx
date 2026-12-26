"use client";

import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Sparkles } from "lucide-react";
import { api, cuisines, explain, money } from "@/lib/shop";
import { Dialog, Notice } from "./common";
import { Button } from "./ui/button";

type Saved = {
  preferred_spice_level: number | null;
  preferred_cuisine: string | null;
  preferred_restaurant: string | null;
};
type Memory = Saved & {
  explicit: Saved;
  completed_orders: number;
  favorite_restaurants: { restaurant_id: string; name: string }[];
  frequent_dishes: { dish_id: string; name: string; orders: number }[];
  meals: { meal: string; orders: number }[];
  spending_range: { low_paise: number; high_paise: number } | null;
};

export function MealMemory({ owner }: { owner: string }) {
  const db = useQueryClient();
  const key = ["preferences", owner];
  const { data, error } = useQuery({
    queryKey: key,
    queryFn: () => api<Memory>("preferences"),
    staleTime: 0,
  });
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");
  const [status, setStatus] = useState("");
  if (error) return <Notice>{explain(error)}</Notice>;
  if (!data) return <p role="status">Checking your preferences…</p>;
  const {
    explicit,
    spending_range: range,
    favorite_restaurants: venues,
  } = data;

  async function update(saved?: Saved) {
    setIssue("");
    setStatus("");
    setBusy(true);
    try {
      const result = saved
        ? await api<Memory>("preferences", "PATCH", saved)
        : await api<Memory>("preferences/inferred", "DELETE");
      db.setQueryData(key, result);
      setStatus(saved ? "Choices saved" : "Learned preferences cleared");
    } catch (e) {
      setIssue(explain(e));
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const spice = form.get("spice");
    void update({
      preferred_cuisine: String(form.get("cuisine") || "") || null,
      preferred_restaurant: String(form.get("restaurant") || "") || null,
      preferred_spice_level: spice ? Number(spice) : null,
    });
  }
  const favorite = explicit.preferred_restaurant;
  return (
    <section className="mt-8 border-t pt-6" aria-labelledby="meal-memory">
      <h2
        id="meal-memory"
        className="flex items-center gap-2 text-xl font-bold"
      >
        <Sparkles size={20} /> Meal preferences
      </h2>
      <p className="muted mb-4 mt-2">
        Your saved choices take priority when Genie recommends a meal.
      </p>
      <form
        className="fields"
        onSubmit={submit}
        onChange={() => setStatus("")}
        key={JSON.stringify(explicit)}
      >
        <label>
          Preferred cuisine
          <select
            name="cuisine"
            defaultValue={explicit.preferred_cuisine ?? ""}
          >
            <option value="">Learn from my orders</option>
            {cuisines.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          Preferred spice level
          <select
            name="spice"
            defaultValue={explicit.preferred_spice_level ?? ""}
          >
            <option value="">Learn from my orders</option>
            {[0, 1, 2, 3, 4, 5].map((n) => (
              <option value={n} key={n}>
                {n} / 5
              </option>
            ))}
          </select>
        </label>
        {(venues.length > 0 || favorite) && (
          <label>
            Favorite restaurant
            <select name="restaurant" defaultValue={favorite ?? ""}>
              <option value="">Learn from my orders</option>
              {favorite &&
                !venues.some((v) => v.restaurant_id === favorite) && (
                  <option value={favorite}>{favorite}</option>
                )}
              {venues.map((v) => (
                <option key={v.restaurant_id} value={v.restaurant_id}>
                  {v.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <Button type="submit" variant="outline" disabled={busy}>
          Save meal choices
        </Button>
      </form>
      <div className="mt-5 space-y-2 rounded-2xl bg-stone-50 p-4 text-sm">
        <h3 className="flex items-center gap-2 font-bold">
          <History size={17} /> From delivered orders
        </h3>
        {range ? (
          <>
            <p>
              {data.completed_orders} delivered · Usually{" "}
              {money(range.low_paise)}–{money(range.high_paise)}
            </p>
            <p>
              {data.frequent_dishes
                .slice(0, 3)
                .map((d) => d.name)
                .join(" · ")}
            </p>
            <p>Most common meal · {data.meals[0]?.meal}</p>
            <p>Ask Genie “Order my usual” to check today’s prices.</p>
            <button
              className="text-link min-h-11"
              onClick={() => setConfirm(true)}
              disabled={busy}
            >
              Clear learned preferences
            </button>
          </>
        ) : (
          <p>
            After your first delivery, Genie can suggest past meals at current
            prices.
          </p>
        )}
      </div>
      {status && (
        <p role="status" className="mt-3 text-sm">
          {status}
        </p>
      )}
      {issue && <Notice>{issue}</Notice>}
      {confirm && (
        <Dialog
          title="Clear learned preferences?"
          onClose={() => setConfirm(false)}
        >
          <p className="mb-5">
            Genie will learn from new orders going forward. Your receipts, saved
            choices and restrictions will stay.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button variant="outline" onClick={() => setConfirm(false)}>
              Keep preferences
            </Button>
            <Button disabled={busy} onClick={() => void update()}>
              Clear preferences
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
