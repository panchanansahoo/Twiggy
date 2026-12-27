"use client";

import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, History, Pin, Sparkles, Trash2 } from "lucide-react";
import { api, cuisines, explain, money } from "@/lib/shop";
import type { ConversationSummary } from "@/lib/chat";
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
  frequent_dishes: {
    dish_id: string;
    name: string;
    orders: number;
    streak?: number;
  }[];
  meals: { meal: string; orders: number }[];
  spending_range: { low_paise: number; high_paise: number } | null;
};
type Note = {
  id: string;
  category: string;
  polarity: "positive" | "negative" | "neutral";
  display_text: string;
  meal: string | null;
  source: "explicit" | "inferred";
  pinned: boolean;
  confidence: number;
  evidence_count: number;
};
type MemoryList = {
  memories: Note[];
  summaries: ConversationSummary[];
  vector_mode: "pinecone" | "lexical";
};

export function MealMemory({ owner }: { owner: string }) {
  const db = useQueryClient();
  const key = ["preferences", owner];
  const notesKey = ["memories", owner];
  const { data, error } = useQuery({
    queryKey: key,
    queryFn: () => api<Memory>("preferences"),
    staleTime: 0,
  });
  const notesQuery = useQuery({
    queryKey: notesKey,
    queryFn: () => api<MemoryList>("memories?include_summaries=true&limit=50"),
    staleTime: 0,
  });
  const [confirmMode, setConfirmMode] = useState<"inferred" | "all" | null>(
    null,
  );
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

  async function refreshAll() {
    await Promise.all([
      db.invalidateQueries({ queryKey: key }),
      db.invalidateQueries({ queryKey: notesKey }),
      db.invalidateQueries({ queryKey: ["conversation-summaries"] }),
    ]);
  }

  async function update(saved?: Saved, mode: "inferred" | "all" = "inferred") {
    setIssue("");
    setStatus("");
    setBusy(true);
    try {
      if (saved) {
        const result = await api<Memory>("preferences", "PATCH", saved);
        db.setQueryData(key, result);
        setStatus("Choices saved");
      } else if (mode === "all") {
        await api<{ deleted: number }>("memories?confirm=true", "DELETE");
        await refreshAll();
        setStatus("All memories and chat summaries cleared");
      } else {
        const result = await api<Memory>("preferences/inferred", "DELETE");
        db.setQueryData(key, result);
        await db.invalidateQueries({ queryKey: notesKey });
        setStatus("Learned preferences cleared");
      }
    } catch (e) {
      setIssue(explain(e));
    } finally {
      setBusy(false);
      setConfirmMode(null);
    }
  }

  async function addNote(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formEl = e.currentTarget;
    const form = new FormData(formEl);
    const text = String(form.get("note") || "").trim();
    if (!text) return;
    setIssue("");
    setStatus("");
    setBusy(true);
    try {
      await api<Note>("memories", "POST", {
        category: String(form.get("category") || "note"),
        polarity: String(form.get("polarity") || "positive"),
        meal: String(form.get("meal") || "") || null,
        display_text: text,
        pinned: true,
      });
      formEl.reset();
      await refreshAll();
      setStatus("Memory note saved");
    } catch (err) {
      setIssue(explain(err));
    } finally {
      setBusy(false);
    }
  }

  async function togglePin(note: Note) {
    setIssue("");
    setBusy(true);
    try {
      await api<Note>("memories/" + note.id, "PATCH", { pinned: !note.pinned });
      await db.invalidateQueries({ queryKey: notesKey });
    } catch (err) {
      setIssue(explain(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeNote(id: string) {
    setIssue("");
    setBusy(true);
    try {
      await api("memories/" + id, "DELETE");
      await refreshAll();
      setStatus("Memory note deleted");
    } catch (err) {
      setIssue(explain(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeSummary(id: string) {
    setIssue("");
    setBusy(true);
    try {
      await api("conversations/" + id + "/summary", "DELETE");
      await refreshAll();
      setStatus("Chat summary deleted");
    } catch (err) {
      setIssue(explain(err));
    } finally {
      setBusy(false);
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
  const noteList = notesQuery.data;

  return (
    <section className="mt-8 border-t pt-6" aria-labelledby="meal-memory">
      <h2
        id="meal-memory"
        className="flex items-center gap-2 text-xl font-bold"
      >
        <Sparkles size={20} /> Meal preferences
      </h2>
      <p className="muted mb-4 mt-2">
        Your saved choices take priority when Genie recommends a meal. Diet,
        allergies, and budgets stay protected above.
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
                .map((d) =>
                  d.streak && d.streak >= 2
                    ? `${d.name} (${d.streak}-order streak)`
                    : d.name,
                )
                .join(" · ")}
            </p>
            <p>Most common meal · {data.meals[0]?.meal}</p>
            <p>Ask Genie “Order my usual” to check today’s prices.</p>
            <button
              type="button"
              className="text-link min-h-11"
              onClick={() => setConfirmMode("inferred")}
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

      <div className="mt-5 space-y-3 rounded-2xl border border-stone-200 bg-white p-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 font-bold">
            <Brain size={17} /> Remembered notes
          </h3>
          {noteList && (
            <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs text-stone-700">
              {noteList.vector_mode === "pinecone"
                ? "Semantic recall (Pinecone)"
                : "Lexical recall"}
            </span>
          )}
        </div>
        <p className="text-stone-600">
          Add soft preferences like “Loves dosa” or “Dislikes mushrooms”. Diet,
          allergens, and budget limits must be saved in your Profile above.
        </p>
        <form className="grid gap-2 sm:grid-cols-4" onSubmit={addNote}>
          <input
            name="note"
            maxLength={240}
            required
            placeholder="e.g. Likes South Indian for breakfast"
            aria-label="Preference note"
            className="rounded-lg border border-stone-300 px-3 py-2 sm:col-span-2"
          />
          <select
            name="polarity"
            aria-label="Preference type"
            defaultValue="positive"
            className="rounded-lg border border-stone-300 px-2 py-2"
          >
            <option value="positive">Like</option>
            <option value="negative">Dislike</option>
            <option value="neutral">Note</option>
          </select>
          <select
            name="category"
            aria-label="Category"
            defaultValue="like"
            className="rounded-lg border border-stone-300 px-2 py-2"
          >
            <option value="like">Preference</option>
            <option value="dislike">Dislike</option>
            <option value="cuisine">Cuisine</option>
            <option value="spice">Spice</option>
            <option value="meal_habit">Meal habit</option>
            <option value="note">Note</option>
          </select>
          <select
            name="meal"
            aria-label="Meal window"
            defaultValue=""
            className="rounded-lg border border-stone-300 px-2 py-2"
          >
            <option value="">Any meal</option>
            <option value="breakfast">Breakfast</option>
            <option value="lunch">Lunch</option>
            <option value="dinner">Dinner</option>
            <option value="late">Late</option>
          </select>
          <Button type="submit" variant="outline" disabled={busy}>
            Add note
          </Button>
        </form>

        {notesQuery.error ? (
          <Notice>{explain(notesQuery.error)}</Notice>
        ) : !noteList?.memories.length ? (
          <p className="text-stone-500">
            No saved notes yet. Tell Genie “Remember I love dosa”.
          </p>
        ) : (
          <ul className="divide-y divide-stone-100">
            {noteList.memories.map((note) => (
              <li
                key={note.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2"
              >
                <div className="min-w-0">
                  <p className="font-medium">{note.display_text}</p>
                  <p className="text-xs text-stone-500">
                    {note.source === "explicit"
                      ? "Explicit"
                      : `Auto-learned · ${Math.round(note.confidence * 100)}%`}
                    {note.meal ? ` · ${note.meal}` : ""}
                    {note.evidence_count > 1
                      ? ` · ${note.evidence_count}×`
                      : ""}
                  </p>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={
                      note.pinned ? "Unpin memory note" : "Pin memory note"
                    }
                    onClick={() => void togglePin(note)}
                    disabled={busy}
                    className="rounded-lg p-2 hover:bg-stone-100"
                  >
                    <Pin
                      size={15}
                      className={note.pinned ? "fill-stone-800" : ""}
                    />
                  </button>
                  <button
                    type="button"
                    aria-label={"Delete " + note.display_text}
                    onClick={() => void removeNote(note.id)}
                    disabled={busy}
                    className="rounded-lg p-2 hover:bg-stone-100"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        {!!noteList?.summaries.length && (
          <div className="border-t pt-3">
            <h4 className="mb-2 font-semibold">Recent chat summaries</h4>
            <ul className="space-y-2">
              {noteList.summaries.map((s) => (
                <li
                  key={s.conversation_id}
                  className="flex items-start justify-between gap-2 rounded-xl bg-stone-50 p-2.5"
                >
                  <div className="min-w-0">
                    <p className="font-medium">{s.title}</p>
                    <p className="text-xs text-stone-600">{s.summary_text}</p>
                  </div>
                  <button
                    type="button"
                    aria-label={"Delete summary " + s.title}
                    onClick={() => void removeSummary(s.conversation_id)}
                    disabled={busy}
                    className="rounded-lg p-2 hover:bg-stone-200"
                  >
                    <Trash2 size={14} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="border-t pt-2">
          <button
            type="button"
            className="text-link min-h-11"
            onClick={() => setConfirmMode("all")}
            disabled={busy}
          >
            Forget all memories & chat summaries
          </button>
        </div>
      </div>

      {status && (
        <p role="status" className="mt-3 text-sm">
          {status}
        </p>
      )}
      {issue && <Notice>{issue}</Notice>}
      {confirmMode && (
        <Dialog
          title={
            confirmMode === "all"
              ? "Forget all saved memories?"
              : "Clear learned preferences?"
          }
          onClose={() => setConfirmMode(null)}
        >
          <p className="mb-5">
            {confirmMode === "all"
              ? "This deletes all remembered notes, auto-learned signals, and chat summaries (and matching Pinecone vectors). Your receipts and Profile safety settings stay."
              : "Genie will clear auto-learned preferences and learn from new orders going forward. Your receipts, pinned notes, saved choices and restrictions will stay."}
          </p>
          <div className="flex flex-wrap gap-3">
            <Button variant="outline" onClick={() => setConfirmMode(null)}>
              Keep preferences
            </Button>
            <Button
              disabled={busy}
              onClick={() => void update(undefined, confirmMode)}
            >
              {confirmMode === "all" ? "Forget all" : "Clear preferences"}
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
