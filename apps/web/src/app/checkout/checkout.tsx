"use client";

import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Hourglass, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  arrival,
  post,
  Rejection,
  rupees,
  type Challenge,
  type Result,
  type Review,
} from "./api";
import { useShop } from "../providers";
import { Connect, field } from "./connect";
import { Details } from "./details";
import { Tracker } from "../orders/tracker";

type Session = { token: string; review: Review; challenge?: Challenge };
type Decision = { action: "approve" | "decline"; key: string };

function Receipt({ result, token }: { result: Result; token?: string }) {
  const [showTracking, setShowTracking] = useState(false);
  if (showTracking && result.status === "placed" && token !== undefined) {
    return (
      <Tracker
        token={token}
        id={result.order_id}
        onBack={() => setShowTracking(false)}
        backLabel="Receipt"
      />
    );
  }
  return (
    <section
      role="status"
      className="mx-auto max-w-lg space-y-4 rounded-3xl border border-[#c6ebd3] bg-[#fffdfb] p-8 shadow-[0_14px_38px_rgba(62,28,8,0.08)]"
    >
      <div className="grid size-14 place-items-center rounded-2xl bg-[#e7f6ec] text-[#146331]">
        <CheckCircle2 className="size-8" aria-hidden />
      </div>
      {result.status === "placed" ? (
        <>
          <h1 className="text-3xl font-extrabold">Order placed</h1>
          <p>
            {rupees(result.total_paise)} · Estimated by{" "}
            {arrival(result.estimated_delivery_time)}
          </p>
          <p className="break-all text-sm text-muted-foreground">
            Order ID {result.order_id}
          </p>
          <p className="text-sm">This test order has no payment or delivery.</p>
          <Button className="w-full" onClick={() => setShowTracking(true)}>
            Track order
          </Button>
        </>
      ) : (
        <>
          <h1 className="text-3xl font-extrabold">Order declined</h1>
          <p>Your items are still in your cart.</p>
        </>
      )}
    </section>
  );
}

export function Checkout() {
  const shop = useShop();
  const [session, setSession] = useState<Session>();
  const [receipt, setReceipt] = useState<{ result: Result; token?: string }>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState<Decision>();
  const [amount, setAmount] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (!session) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [session]);

  async function reviewCart(token: string) {
    const review = await post<Review>(
      "orders/preview",
      {},
      token,
      crypto.randomUUID(),
    );
    setAmount("");
    setPassword("");
    setError("");
    setNow(Date.now());
    setSession({ token, review });
  }

  if (receipt) return <Receipt {...receipt} />;
  if (!session) return <Connect onReview={reviewCart} />;
  const { review, challenge, token } = session;
  const seconds = Math.ceil(
    (Date.parse((challenge ?? review).expires_at) - now) / 1000,
  );
  const exact = rupees(review.total_paise, false);
  const matched = amount.trim() === exact;
  const needsPassword = Boolean(challenge?.requires_password_step_up);
  const passwordReady = !needsPassword || password.length > 0;
  const stale =
    !token &&
    (!shop.cart ||
      shop.cart.cart_version !== review.cart_version ||
      shop.cart.total_paise !== review.total_paise ||
      shop.updating);
  const finalStep = !!challenge || !review.requires_additional_confirmation;

  async function decide(action: Decision["action"]) {
    if (pending.current || (retry && action !== retry.action)) return;
    if (challenge && action === "approve" && (!matched || !passwordReady)) return;
    const decision = retry ?? { action, key: crypto.randomUUID() };
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const outcome = await post<Challenge | Result>(
        "orders/place",
        {
          confirmation_id: review.confirmation_id,
          action,
          ...(challenge &&
            action === "approve" && {
              challenge_id: challenge.challenge_id,
              approved_total_paise: review.total_paise,
              ...(needsPassword && { current_password: password }),
            }),
        },
        token,
        decision.key,
      );
      if (outcome.status === "additional_confirmation_required") {
        if (
          challenge ||
          !review.requires_additional_confirmation ||
          outcome.total_paise !== review.total_paise ||
          !outcome.challenge_id
        ) {
          throw new Rejection("The order changed. Review your cart again.");
        }
        setPassword("");
        setSession({ review, token, challenge: outcome });
        setNow(Date.now());
      } else {
        setPassword("");
        setSession(undefined);
        if (!token) shop.cartChanged();
        setReceipt({
          result: outcome,
          token: outcome.status === "placed" ? token : undefined,
        });
      }
      setRetry(undefined);
    } catch (failure) {
      if (failure instanceof Rejection) {
        setPassword("");
        setRetry(undefined);
        setError(failure.message);
      } else {
        setRetry(decision);
        setError(
          "The result is unknown. Retry this same decision to check its status.",
        );
      }
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return (
    <div className="[overflow-wrap:anywhere]">
      <h1
        className="mb-7 text-3xl font-extrabold tracking-tight sm:text-4xl"
        aria-live="polite"
      >
        {challenge ? "Confirm your total" : "Review your order"}
      </h1>
      <div className="grid items-start gap-6 md:grid-cols-[1.35fr_1fr]">
        <Details review={review} />
        <section className="space-y-5 rounded-3xl border border-[#e7dfd4] bg-[#fffdfb] p-5 shadow-[0_10px_30px_rgba(62,28,8,0.06)] sm:p-7">
          <h2 className="flex items-center gap-2 font-bold text-primary">
            <ShieldCheck className="size-5" aria-hidden />
            {challenge
              ? "Second approval"
              : finalStep
                ? "Final approval"
                : "First approval"}
          </h2>
          <ul className="space-y-2 text-sm/5 text-muted-foreground">
            {review.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
          {error && (
            <p role="alert" className="text-sm font-semibold text-red-800">
              {error}
            </p>
          )}
          {retry ? (
            <Button
              disabled={busy}
              className="w-full"
              onClick={() => decide(retry.action)}
            >
              Retry same decision
            </Button>
          ) : error || stale || seconds <= 0 ? (
            <>
              {!error && (
                <p role="alert">
                  {stale
                    ? "The cart changed. Review it again."
                    : "This approval expired."}
                </p>
              )}
              <Button
                disabled={busy}
                className="w-full"
                onClick={() => {
                  setPassword("");
                  setSession(undefined);
                }}
              >
                Review again
              </Button>
            </>
          ) : (
            <>
              {challenge && (
                <>
                  <label className="block text-sm font-bold">
                    Re-enter the total in rupees
                    <span className="mt-1 block font-medium text-muted-foreground">
                      Type {exact} to confirm.
                    </span>
                    <input
                      className={field}
                      inputMode="decimal"
                      autoComplete="off"
                      value={amount}
                      onChange={(event) => setAmount(event.target.value)}
                      disabled={busy}
                    />
                  </label>
                  {needsPassword && (
                    <label className="block text-sm font-bold">
                      Current password
                      <span className="mt-1 block font-medium text-muted-foreground">
                        Confirm your account password to place orders above ₹2,000.
                      </span>
                      <input
                        className={field}
                        type="password"
                        autoComplete="current-password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        disabled={busy}
                      />
                    </label>
                  )}
                </>
              )}
              <p className="inline-flex w-fit items-center gap-2 rounded-full border border-[#c6ebd3] bg-[#e7f6ec] px-3 py-1 text-xs font-bold tabular-nums text-[#146331]">
                <Hourglass aria-hidden className="size-3.5" /> Approval expires in{" "}
                {seconds}s
              </p>
              <div className="grid gap-2">
                <Button
                  className="min-h-12"
                  disabled={busy || (!!challenge && (!matched || !passwordReady))}
                  onClick={() => decide("approve")}
                >
                  {challenge
                    ? "Approve and place order"
                    : finalStep
                      ? "Place order"
                      : "Confirm order"}
                </Button>
                <Button
                  variant="outline"
                  disabled={busy}
                  onClick={() => decide("decline")}
                >
                  Decline
                </Button>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
