import Link from "next/link";
import { useShop } from "../providers";
import { useState, useRef, useEffect, type FormEvent } from "react";
import { ArrowRight, ShoppingBag } from "lucide-react";
import { Button } from "@/components/ui/button";
import { post, Rejection } from "./api";

export const field =
  "mt-2 block min-h-12 w-full rounded-xl border border-[#d9cfc2] bg-[#fffdfb] px-3 text-base font-medium focus:border-[#d6420c] focus:outline-none focus:ring-2 focus:ring-[#f65d21]/20";

export function Connect({
  onReview,
  orders = false,
}: {
  onReview: (token: string) => Promise<void>;
  orders?: boolean;
}) {
  const { profile, pending } = useShop();
  const started = useRef(false);
  const [useToken, setUseToken] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (profile && !started.current) {
      started.current = true;
      onReview("").catch((e) =>
        setError(
          e instanceof Rejection ? e.message : "Couldn’t connect. Try again.",
        ),
      );
    }
  }, [profile, onReview]);
  if (pending || (profile && !error))
    return <div className="skeleton" role="status" aria-label="Loading" />;
  if (profile && error)
    return (
      <section className="narrow block-card">
        <h1>{orders ? "Your orders" : "Checkout"}</h1>
        <p className="my-4" role="alert">
          {error}
        </p>
        <Link href="/cart" className="text-link">
          View cart
        </Link>
        <Link href="/addresses" className="text-link">
          Manage delivery address
        </Link>
        <Link href="/explore" className="text-link">
          Explore restaurants
        </Link>
        <Button
          onClick={() => {
            started.current = false;
            setError("");
          }}
        >
          Retry
        </Button>
      </section>
    );

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    const fields = event.currentTarget.elements;
    const value = (id: string) =>
      (fields.namedItem(id) as HTMLInputElement).value;
    try {
      const token = useToken
        ? value("token")
            .trim()
            .replace(/^Bearer\s+/i, "")
        : (
            await post<{ access_token: string }>("auth/login", {
              email: value("email").trim(),
              password: value("password"),
            })
          ).access_token;
      if (!token) throw new Rejection("Enter an access token.");
      await onReview(token);
    } catch (failure) {
      setError(
        failure instanceof Rejection
          ? failure.message
          : "Couldn’t reach Twiggy. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mx-auto max-w-md rounded-3xl border border-[#e7dfd4] bg-[#fffdfb] p-6 shadow-[0_14px_38px_rgba(62,28,8,0.08)] sm:mt-6 sm:p-9">
      <span className="brand-icon mb-6">
        <ShoppingBag aria-hidden size={24} />
      </span>
      <h1 className="text-3xl font-extrabold tracking-tight">
        {orders ? "Your orders" : "Checkout"}
      </h1>
      <p className="mt-2 text-sm/6 text-muted-foreground">
        {orders
          ? useToken
            ? "Enter the token you used to place your order."
            : "Sign in to view your orders and follow a delivery."
          : (useToken
              ? "Use the access token for the cart you want to review."
              : "Sign in to review the items in your cart.") +
            " No payment will be taken."}
      </p>
      <form
        className="mt-6 space-y-5 text-sm font-bold"
        method="post"
        onSubmit={connect}
      >
        {useToken ? (
          <label className="block">
            Access token
            <input
              id="token"
              type="password"
              autoComplete="off"
              className={field}
              required
            />
          </label>
        ) : (
          <>
            <label className="block">
              Email address
              <input
                id="email"
                type="email"
                autoComplete="username"
                className={field}
                required
              />
            </label>
            <label className="block">
              Password
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                className={field}
                required
              />
            </label>
          </>
        )}
        {error && (
          <p role="alert" className="text-sm font-medium text-red-800">
            {error}
          </p>
        )}
        <Button type="submit" className="min-h-12 w-full" disabled={busy}>
          {busy ? "Checking…" : orders ? "View orders" : "Review cart"}{" "}
          <ArrowRight aria-hidden />
        </Button>
        <Button
          className="w-full"
          variant="ghost"
          disabled={busy}
          onClick={() => {
            setError("");
            setUseToken(!useToken);
          }}
        >
          {useToken ? "Sign in with email" : "Use an access token"}
        </Button>
      </form>
    </section>
  );
}
