"use client";

import { useState } from "react";
import { ArrowRight, Bike, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Connect } from "../checkout/connect";
import { rupees } from "../checkout/api";
import { labels, read, stamp, type Page } from "./client";
import { Tracker } from "./tracker";

export function Orders() {
  const [session, setSession] = useState<{ token: string; list: Page }>();
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(token: string, page = 1) {
    const list = await read<Page>("?page_size=8&page=" + page, token);
    setSession({ token, list });
    setError("");
  }

  if (!session) return <Connect orders onReview={load} />;
  const { list, token } = session;
  async function refresh(page: number) {
    setBusy(true);
    try {
      await load(token, page);
    } catch {
      setError(
        "Couldn’t refresh your orders. Try again or sign in with a fresh session.",
      );
    } finally {
      setBusy(false);
    }
  }
  if (selected)
    return (
      <Tracker
        token={token}
        id={selected}
        backLabel="All orders"
        onBack={() => {
          setSelected("");
          void refresh(list.page);
        }}
      />
    );

  return (
    <section className="mx-auto max-w-3xl">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-extrabold tracking-tight">Your orders</h1>
        <div className="flex gap-1">
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => refresh(list.page)}
          >
            <RefreshCw aria-hidden /> {busy ? "Loading…" : "Refresh"}
          </Button>
          {token && (
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => setSession(undefined)}
            >
              Switch account
            </Button>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="mb-4 text-sm font-semibold text-red-800">
          {error}
        </p>
      )}
      {list.orders.length === 0 && (
        <div className="space-y-3 rounded-3xl border border-[#e7dfd4] bg-[#fffdfb] p-8 text-center shadow-[0_6px_24px_rgba(62,28,8,0.05)]">
          <div className="brand-icon mx-auto">
            <Bike aria-hidden className="size-7" />
          </div>
          <h2 className="text-xl font-bold">No orders yet</h2>
          <p className="text-sm text-muted-foreground">
            Orders placed with this account will appear here.
          </p>
        </div>
      )}
      <ul className="divide-y divide-[#eee7dc] overflow-hidden rounded-3xl bg-[#fffdfb] shadow-[0_8px_28px_rgba(62,28,8,0.06)] not-empty:border not-empty:border-[#e7dfd4]">
        {list.orders.map((order) => (
          <li key={order.order_id}>
            <button
              className="flex min-h-24 w-full flex-col items-stretch gap-3 p-5 text-left transition hover:bg-[#fff6ed] focus-visible:-outline-offset-4 sm:flex-row sm:items-center sm:gap-4 sm:p-6"
              onClick={() => setSelected(order.order_id)}
            >
              <div className="min-w-0 grow space-y-1">
                <p className="text-base font-bold text-[#1b1612] sm:truncate">
                  <bdi>{order.restaurant.name}</bdi>
                </p>
                <p className="text-xs font-medium text-muted-foreground tabular-nums">
                  {stamp(order.placed_at)} IST
                </p>
              </div>
              <div className="flex items-center justify-between gap-3 sm:justify-end sm:gap-4">
                <div className="flex items-center gap-3 sm:flex-col sm:items-end sm:gap-1.5">
                  <p
                    className={
                      order.status === "CANCELLED"
                        ? "inline-flex rounded-full bg-[#f5efe6] px-2.5 py-0.5 text-xs font-bold text-[#5e564e]"
                        : "inline-flex rounded-full bg-[#e7f6ec] px-2.5 py-0.5 text-xs font-bold text-[#146331]"
                    }
                  >
                    {labels[order.status]}
                  </p>
                  <p className="text-sm font-extrabold text-[#1b1612] tabular-nums">
                    {rupees(order.total_paise)}
                  </p>
                </div>
                <ArrowRight className="size-4 shrink-0 text-[#b43608]" aria-hidden />
              </div>
            </button>
          </li>
        ))}
      </ul>
      {list.total > list.page_size && (
        <div className="mt-5 flex items-center justify-between">
          <Button
            variant="outline"
            disabled={busy || list.page === 1}
            onClick={() => refresh(list.page - 1)}
          >
            Previous
          </Button>
          <span className="text-sm">Page {list.page}</span>
          <Button
            variant="outline"
            disabled={busy || list.page * list.page_size >= list.total}
            onClick={() => refresh(list.page + 1)}
          >
            Next
          </Button>
        </div>
      )}
    </section>
  );
}
