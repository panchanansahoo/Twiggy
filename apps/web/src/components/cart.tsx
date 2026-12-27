"use client";
import { useState } from "react";
import Link from "next/link";
import {
  ShoppingBag,
  Plus,
  Minus,
  Trash2,
  Clock3,
  ArrowRight,
  Store,
} from "lucide-react";
import { useShop } from "@/app/providers";
import { money, type Dish } from "@/lib/shop";
import { Food, Notice, Skeleton } from "./common";
import { Button, buttonVariants } from "@/components/ui/button";

export function Stepper({
  id,
  qty,
  name,
}: {
  id: string;
  qty: number;
  name: string;
}) {
  const { cart, updating, update } = useShop();
  const change = (next: number) => {
    const base = "cart/items/" + id;
    const version = cart?.cart_version;
    void (next
      ? update(base, "PATCH", { quantity: next, expected_version: version })
      : update(base + "?expected_version=" + version, "DELETE"));
  };
  return (
    <div className="stepper">
      <button
        aria-label={"Decrease " + name}
        disabled={updating}
        onClick={() => change(qty - 1)}
      >
        <Minus size={15} />
      </button>
      <span>{qty}</span>
      <button
        aria-label={"Increase " + name}
        disabled={updating}
        onClick={() => change(qty + 1)}
      >
        <Plus size={15} />
      </button>
    </div>
  );
}
export function Add({ dish }: { dish: Dish }) {
  const { cart, updating, update } = useShop();
  const id = dish.id || dish.dish_id;
  const row = cart?.items.find((item) => item.dish_id === id);
  if (
    !row &&
    (dish.is_open === false ||
      dish.available === false ||
      dish.eligible === false)
  )
    return (
      <span className="add add-muted text-xs">
        {dish.is_open === false ? "Closed" : "Unavailable"}
      </span>
    );
  if (row) return <Stepper id={row.id} qty={row.quantity} name={row.name} />;
  return (
    <button
      className="add"
      disabled={updating || !cart}
      aria-label={"Add " + dish.name}
      onClick={() =>
        update("cart/items", "POST", {
          dish_id: id,
          quantity: 1,
          expected_version: cart?.cart_version,
        })
      }
    >
      Add <Plus size={15} />
    </button>
  );
}

export function CartPanel({
  onClose,
  review,
  reviewPending = false,
}: {
  onClose?: () => void;
  review?: () => void;
  reviewPending?: boolean;
}) {
  const {
    cart,
    cartError,
    refreshCart,
    profile,
    pending,
    update,
    updating,
    offline,
  } = useShop();
  const [clear, setClear] = useState(false);
  if (!cart && (pending || (profile && !cartError))) return <Skeleton n={1} />;
  if (!cart?.items.length)
    return (
      <div className="empty">
        <div className="empty-art">
          <ShoppingBag size={44} />
        </div>
        <h3>Nothing in your cart yet</h3>
        {cartError ? (
          <Notice retry={refreshCart}>{cartError}</Notice>
        ) : (
          <p>Choose a dish to get started.</p>
        )}
        <Link href="/explore" className="text-link" onClick={onClose}>
          Explore restaurants <ArrowRight size={15} />
        </Link>
      </div>
    );
  const limit = cart.order_budget_paise ?? cart.profile_budget_paise;
  return (
    <div className="basket">
      <div className="basket-title">
        <Store size={17} />
        <strong>{cart.restaurant?.name}</strong>
        <button className="small-link" onClick={() => setClear(!clear)}>
          Clear
        </button>
      </div>
      {clear && (
        <div className="flex flex-wrap gap-2 items-center text-xs">
          <Button variant="outline" onClick={() => setClear(false)}>
            Keep items
          </Button>
          <Button
            onClick={() => {
              void update(
                "cart?expected_version=" + cart.cart_version,
                "DELETE",
              );
              setClear(false);
            }}
          >
            Clear cart
          </Button>
        </div>
      )}
      {cart.items.map((row) => (
        <div className="line-item" key={row.id}>
          <Food name={row.name} />
          <div>
            <strong>{row.name}</strong>
            {row.allergens === null && (
              <div className="fine">Allergens unknown</div>
            )}
            {!!row.allergens?.length && (
              <div className="fine">
                Contains{" "}
                {row.allergens.map((a) => a.replaceAll("_", " ")).join(", ")}
              </div>
            )}
            <Stepper name={row.name} id={row.id} qty={row.quantity} />
          </div>
          <div className="text-right">
            {money(row.line_total_paise)}
            <button
              className="remove"
              disabled={updating}
              onClick={() =>
                update(
                  "cart/items/" +
                    row.id +
                    "?expected_version=" +
                    cart.cart_version,
                  "DELETE",
                )
              }
              aria-label={"Remove " + row.name}
            >
              <Trash2 size={16} />
            </button>
          </div>
        </div>
      ))}
      {cart.eta_minutes != null && (
        <p className="arrival">
          <Clock3 size={16} />
          {cart.eta_minutes} min delivery
        </p>
      )}
      <dl className="totals">
        <div>
          <dt>Subtotal</dt>
          <dd>{money(cart.subtotal_paise)}</dd>
        </div>
        <div>
          <dt>Fees</dt>
          <dd>{money(cart.fees_paise)}</dd>
        </div>
        <div>
          <dt>Total</dt>
          <dd>{money(cart.total_paise)}</dd>
        </div>
      </dl>
      {limit != null && <p className="muted">Budget {money(limit)}</p>}
      {cartError && <Notice retry={refreshCart}>{cartError}</Notice>}
      {cart.warnings.map((w) => (
        <p className="cart-warning" key={w}>
          {w.replaceAll("_", " ")}
        </p>
      ))}
      {profile && !profile.is_evaluation && profile.lat == null && (
        <Link className="text-link" href="/addresses" onClick={onClose}>
          Add delivery coordinates
        </Link>
      )}
      {onClose && !review && (
        <Link className="text-link" href="/cart" onClick={onClose}>
          Open full cart
        </Link>
      )}
      {review ? (
        <Button
          className="w-full min-h-12"
          disabled={updating || offline || reviewPending}
          onClick={review}
        >
          Review order <ArrowRight />
        </Button>
      ) : (
        <Link
          className={buttonVariants({ className: "w-full min-h-12" })}
          href="/checkout"
          onClick={onClose}
        >
          Review order <ArrowRight />
        </Link>
      )}
    </div>
  );
}
