"use client";

import { useEffect, useState } from "react";
import {
  ArrowLeft,
  Bike,
  Check,
  ChefHat,
  CircleCheck,
  Clock3,
  ShieldCheck,
  Store,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { post, Rejection, rupees } from "../checkout/api";
import {
  labels,
  read,
  stamp,
  terminal,
  watch,
  type Details,
  type State,
  type Tracking,
} from "./client";

const steps: State[] = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
const icons = {
  PLACED: Clock3,
  ACCEPTED: Store,
  PREPARING: ChefHat,
  OUT_FOR_DELIVERY: Bike,
  DELIVERED: CircleCheck,
  CANCELLED: X,
};

export function Timeline({ order }: { order: Tracking }) {
  const stages =
    order.status === "CANCELLED" ? order.history.map((e) => e.status) : steps;
  return (
    <ol aria-label="Delivery timeline">
      {stages.map((step, index) => {
        const event = order.history.find((change) => change.status === step);
        const current = step === order.status;
        const Icon = event && !current ? Check : icons[step];
        return (
          <li
            key={step}
            aria-current={current ? "step" : undefined}
            className="relative flex items-start gap-4 pb-6 last:pb-0"
          >
            {index < stages.length - 1 && (
              <span
                className={`absolute bottom-0 left-5 top-10 w-px ${event && !current ? "bg-ring" : "bg-border"}`}
              />
            )}
            <span
              className={`grid size-10 shrink-0 place-items-center rounded-full ${
                current
                  ? "bg-gradient-to-b from-[#e0480f] to-[#b83607] text-primary-foreground shadow-[0_0_0_5px_rgba(246,93,33,0.16)]"
                  : event
                    ? "bg-[#e7f6ec] text-[#146331]"
                    : "bg-muted text-muted-foreground"
              }`}
            >
              <Icon className="size-5" aria-hidden />
            </span>
            <span
              className={`pt-0.5 text-sm font-bold ${!event ? "text-muted-foreground" : ""}`}
            >
              {labels[step]}
              {event ? (
                <time
                  className="mt-1 block text-xs font-medium text-muted-foreground"
                  dateTime={event.created_at}
                >
                  {stamp(event.created_at)} IST
                </time>
              ) : (
                <span className="sr-only"> pending</span>
              )}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

type Props = {
  token: string;
  id: string;
  backLabel: string;
  onBack: () => void;
};

export function useOrderStream(token: string, id: string) {
  const [order, setOrder] = useState<Details>();
  const [error, setError] = useState("");
  const [connection, setConnection] = useState("Connecting…");

  const [attempt, setAttempt] = useState(0);
  const path = "/" + encodeURIComponent(id);
  const finished = order ? terminal(order.status) : false;

  useEffect(() => {
    if (finished) return;
    const controller = new AbortController();
    let stop: (() => void) | undefined;
    async function load() {
      try {
        const current = await read<Details>(path, token, controller.signal);
        if (controller.signal.aborted) return;
        setOrder(current);
        if (terminal(current.status)) return;
        const cursor = current.history.at(-1)?.sequence ?? 0;
        stop = watch(
          token,
          id,
          cursor,
          (change) => {
            setOrder((prev) => {
              if (!prev || terminal(prev.status)) return prev;
              return {
                ...prev,
                status: change.status,
                history: [...prev.history, change],
                can_cancel:
                  change.status === "PLACED" || change.status === "ACCEPTED",
              };
            });
          },
          setConnection,
        );
      } catch (failure) {
        if (controller.signal.aborted) return;
        setError(
          failure instanceof Rejection
            ? failure.message
            : "We couldn’t load this order.",
        );
      }
    }
    void load();
    const online = () => {
      setError("");
      setAttempt((n) => n + 1);
    };
    window.addEventListener("online", online);
    return () => {
      window.removeEventListener("online", online);
      controller.abort();
      stop?.();
    };
  }, [token, id, path, attempt, finished]);

  return {
    path,
    order,
    error,
    connection,
    finished,
    setOrder,
    setError,
    setAttempt,
  };
}

export function Tracker({ token, id, backLabel, onBack }: Props) {
  const {
    path,
    order,
    error,
    connection,
    finished,
    setOrder,
    setError,
    setAttempt,
  } = useOrderStream(token, id);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  async function cancel() {
    setBusy(true);
    setError("");
    try {
      const result = await post<Tracking>(
        "orders" + path + "/cancel",
        {},
        token,
      );
      setOrder((previous) => previous && { ...previous, ...result });
    } catch (failure) {
      setError(
        failure instanceof Rejection
          ? failure.message
          : "Cancellation unconfirmed. Check the latest status.",
      );
      setAttempt((n) => n + 1);
    } finally {
      setConfirm(false);
      setBusy(false);
    }
  }

  return (
    <section className="space-y-6 [overflow-wrap:anywhere]">
      <Button variant="ghost" className="-ml-3" onClick={onBack}>
        <ArrowLeft aria-hidden />
        {backLabel}
      </Button>
      <div
        aria-live="polite"
        className="flex flex-wrap items-center justify-between gap-3"
      >
        <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
          {order
            ? labels[order.status]
            : error
              ? "Order unavailable"
              : "Loading order…"}
        </h1>
        {order && !finished && (
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold ${
              /live|connected/i.test(connection)
                ? "border border-[#bfe6cd] bg-[#e7f6ec] text-[#146331]"
                : "border border-[#f5cf9e] bg-[#fff5e6] text-[#8a2f06]"
            }`}
          >
            <span
              className={`size-2 rounded-full ${
                /live|connected/i.test(connection) ? "bg-[#16a34a]" : "bg-[#d97706]"
              }`}
              aria-hidden
            />
            {connection}
          </span>
        )}
      </div>
      {error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card p-4 text-sm"
        >
          {error}
          <Button
            variant="outline"
            onClick={() => {
              setError("");
              setAttempt((n) => n + 1);
            }}
          >
            Check again
          </Button>
        </div>
      )}
      {order && (
        <div className="grid items-start gap-6 md:grid-cols-2">
          <div className="rounded-3xl border border-[#e7dfd4] bg-[#fffdfb] p-6 shadow-[0_10px_30px_rgba(62,28,8,0.06)] sm:p-8">
            {!finished && order.estimated_delivery_time && (
              <p className="arrival mb-5">
                <Clock3 size={16} />
                Estimated delivery {stamp(order.estimated_delivery_time)} IST
              </p>
            )}
            <Timeline order={order} />
            {order.can_cancel && (
              <div className="mt-6 space-y-3 border-t pt-5">
                <p className="text-sm text-muted-foreground">
                  {confirm
                    ? "Cancel this order? This cannot be undone."
                    : "You can cancel until preparation starts."}
                </p>
                {confirm ? (
                  <div className="flex flex-wrap gap-2">
                    <Button disabled={busy} onClick={cancel}>
                      Confirm cancellation
                    </Button>
                    <Button
                      variant="ghost"
                      disabled={busy}
                      onClick={() => setConfirm(false)}
                    >
                      Keep order
                    </Button>
                  </div>
                ) : (
                  <Button variant="outline" onClick={() => setConfirm(true)}>
                    Cancel order
                  </Button>
                )}
              </div>
            )}
          </div>
          <div className="space-y-5 rounded-3xl border border-[#e7dfd4] bg-[#fffdfb] p-6 shadow-[0_10px_30px_rgba(62,28,8,0.06)] sm:p-8">
            <div>
              <h2 className="text-xl font-bold tracking-tight">
                <bdi>{order.restaurant.name}</bdi>
              </h2>
              <p className="mt-2 text-xs text-muted-foreground">
                Order ID {order.order_id}
              </p>
            </div>
            <ul className="space-y-3 border-y border-[#eee7dc] py-5 text-sm tabular-nums">
              {order.items.map((item) => (
                <li key={item.dish_id} className="flex justify-between gap-3">
                  <span>
                    {item.quantity} × <bdi>{item.name}</bdi>
                  </span>
                  <span>{rupees(item.line_total_paise)}</span>
                </li>
              ))}
              <li className="flex justify-between text-muted-foreground">
                <span>Fees</span>
                <span>{rupees(order.fees_paise)}</span>
              </li>
              <li className="flex justify-between border-t border-dashed border-[#cfc5b8] pt-3 text-lg font-extrabold">
                <span>Total</span>
                <span className="text-primary">{rupees(order.total_paise)}</span>
              </li>
            </ul>
            {order.delivery_address && (
              <p className="text-sm">
                <bdi>
                  {order.delivery_address.address_line},{" "}
                  {order.delivery_address.city}
                </bdi>
              </p>
            )}
            {order.safety_certificate && (
              <details
                className="rounded-2xl border border-[#c6ebd3] bg-[#f3fbf6] p-4 text-xs"
                open
              >
                <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-bold">
                  <ShieldCheck className="size-4 text-emerald-700" aria-hidden />
                  Proof of Safety
                  <span className="ml-auto font-mono text-[11px] font-medium text-muted-foreground">
                    #{order.safety_certificate.verification_code}
                  </span>
                </summary>
                <ul className="mt-3 space-y-2 text-muted-foreground">
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700" />
                    <span>
                      <strong className="text-foreground">Diet:</strong>{" "}
                      {order.safety_certificate.effective_diet || "Verified"}
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700" />
                    <span>
                      <strong className="text-foreground">Allergens:</strong>{" "}
                      {order.safety_certificate.excluded_allergens.length
                        ? "Excluded " +
                          order.safety_certificate.excluded_allergens
                            .map((a) => a.replaceAll("_", " "))
                            .join(", ")
                        : "None declared"}
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700" />
                    <span>
                      <strong className="text-foreground">Budget:</strong>{" "}
                      {rupees(order.safety_certificate.total_paise)} (incl.{" "}
                      {rupees(order.safety_certificate.fees_paise)} fee)
                      {order.safety_certificate.order_budget_paise != null
                        ? ` vs ${rupees(order.safety_certificate.order_budget_paise)} cap`
                        : order.safety_certificate.profile_budget_paise != null
                          ? ` vs ${rupees(order.safety_certificate.profile_budget_paise)} cap`
                          : " · no cap"}
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700" />
                    <span>
                      <strong className="text-foreground">Approvals:</strong>{" "}
                      {order.safety_certificate.approval_stages_completed}/
                      {order.safety_certificate.approval_stages_required} stages
                      verified
                      {order.safety_certificate.approval_stages_required === 2
                        ? " (high-value > ₹2,000)"
                        : ""}
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700" />
                    <span>
                      <strong className="text-foreground">
                        Hours & injection guard:
                      </strong>{" "}
                      Open at placement (DB trigger) · descriptions excluded
                    </span>
                  </li>
                </ul>
              </details>
            )}
            <p className="text-xs/5 text-muted-foreground">
              Simulated delivery. No payment or dispatch takes place.
            </p>
          </div>
        </div>
      )}
    </section>
  );
}
