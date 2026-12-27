import { Clock3, MapPin, Utensils } from "lucide-react";
import { arrival, rupees, type Review } from "./api";

export function Details({
  review,
}: {
  review: Omit<Review, "confirmation_id">;
}) {
  const address = review.delivery_address;
  return (
    <section className="min-w-0 rounded-3xl border border-[#e7dfd4] bg-[#fffdfb] p-5 shadow-[0_10px_30px_rgba(62,28,8,0.06)] sm:p-7">
      <h2 className="flex items-center gap-3 text-xl font-bold tracking-tight">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-[#fff1e4] text-[#b43608]">
          <Utensils aria-hidden className="size-4" />
        </span>
        <bdi>{review.restaurant.name}</bdi>
      </h2>
      <ul className="my-5 divide-y divide-[#eee7dc] border-y border-[#eee7dc]">
        {review.items.map((item) => (
          <li
            key={item.id}
            className="flex items-start justify-between gap-3 py-4 text-sm font-semibold"
          >
            <div>
              <bdi>{item.name}</bdi>
              <p className="mt-1 font-medium text-muted-foreground tabular-nums">
                {item.quantity} × {rupees(item.unit_price_paise)}
              </p>
            </div>
            <span className="tabular-nums">
              {rupees(item.line_total_paise)}
            </span>
          </li>
        ))}
      </ul>
      <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-sm text-muted-foreground [&_dd]:text-right [&_dd]:tabular-nums">
        <dt>Subtotal</dt>
        <dd>{rupees(review.subtotal_paise)}</dd>
        <dt>Fees</dt>
        <dd>{rupees(review.fees_paise)}</dd>
        <dt className="mt-2 border-t border-dashed border-[#cfc5b8] pt-3 text-xl font-extrabold text-[#1b1612]">
          Total
        </dt>
        <dd className="mt-2 border-t border-dashed border-[#cfc5b8] pt-3 text-xl font-extrabold text-primary">
          {rupees(review.total_paise)}
        </dd>
      </dl>
      <div className="mt-6 space-y-3 border-t border-[#eee7dc] pt-5 text-sm">
        <p className="flex gap-2">
          <MapPin className="size-5 shrink-0 text-[#b43608]" aria-hidden />
          <bdi>
            {address.address_line}, {address.city}
          </bdi>
        </p>
        <p className="flex gap-2 tabular-nums">
          <Clock3 className="size-5 shrink-0 text-[#146331]" aria-hidden />
          Estimated by {arrival(review.estimated_delivery_time)} (
          {review.eta_minutes} min)
        </p>
        <p className="rounded-xl border border-[#e7dfd4] bg-[#faf5ed] px-4 py-3 text-xs/5 font-medium text-[#3f362f]">
          Diet <strong className="text-[#1b1612]">{review.diet}</strong> ·
          Excluded allergens{" "}
          <strong className="text-[#1b1612]">
            {review.excluded_allergens.join(", ") || "None declared"}
          </strong>
        </p>
      </div>
    </section>
  );
}
