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
        <div className="space-y-3 rounded-3xl border bg-card p-7">
          <Bike aria-hidden className="size-8 text-brand" />
          <h2 className="text-xl font-bold">No orders yet</h2>
          <p className="text-sm text-muted-foreground">
            Orders placed with this account will appear here.
          </p>
        </div>
      )}
      <ul className="divide-y overflow-hidden rounded-3xl bg-card shadow-xs not-empty:border">
        {list.orders.map((order) => (
          <li key={order.order_id}>
            <button
              className="flex min-h-24 w-full items-center gap-4 p-5 text-left hover:bg-muted focus-visible:-outline-offset-4 sm:p-6"
              onClick={() => setSelected(order.order_id)}
            >
              <div className="min-w-0 grow space-y-2">
                <p className="truncate font-bold">
                  <bdi>{order.restaurant.name}</bdi>
                </p>
                <p className="text-xs font-medium text-muted-foreground">
                  {stamp(order.placed_at)} IST
                </p>
              </div>
              <div className="space-y-2 text-right">
                <p className="text-sm font-bold text-ring">
                  {labels[order.status]}
                </p>
                <p className="text-xs font-semibold">
                  {rupees(order.total_paise)}
                </p>
              </div>
              <ArrowRight className="size-4 shrink-0" aria-hidden />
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
