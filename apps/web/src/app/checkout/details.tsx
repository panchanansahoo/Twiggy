import { Clock3, MapPin, Utensils } from "lucide-react";
import { arrival, rupees, type Review } from "./api";

export function Details({
  review,
}: {
  review: Omit<Review, "confirmation_id">;
}) {
  const address = review.delivery_address;
  return (
    <section className="min-w-0 rounded-3xl border bg-card p-5 shadow-xs sm:p-7">
      <h2 className="flex items-center gap-3 text-xl font-bold tracking-tight">
        <Utensils aria-hidden className="size-5 shrink-0 text-brand" />
        <bdi>{review.restaurant.name}</bdi>
      </h2>
      <ul className="my-5 divide-y border-y">
        {review.items.map((item) => (
          <li
            key={item.id}
            className="flex items-start justify-between gap-3 py-4 text-sm font-semibold"
          >
            <div>
              <bdi>{item.name}</bdi>
              <p className="mt-1 font-medium text-muted-foreground">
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
        <dt className="text-xl font-extrabold text-primary">Total</dt>
        <dd className="text-xl font-extrabold text-primary">
          {rupees(review.total_paise)}
        </dd>
      </dl>
      <div className="mt-6 space-y-3 border-t pt-5 text-sm">
        <p className="flex gap-2">
          <MapPin className="size-5 shrink-0" aria-hidden />
          <bdi>
            {address.address_line}, {address.city}
          </bdi>
        </p>
        <p className="flex gap-2">
          <Clock3 className="size-5 shrink-0" aria-hidden />
          Estimated by {arrival(review.estimated_delivery_time)} (
          {review.eta_minutes} min)
        </p>
        <p className="rounded-xl bg-muted px-4 py-3 text-xs/5 font-medium">
          Diet <strong>{review.diet}</strong> · Excluded allergens{" "}
          <strong>
            {review.excluded_allergens.join(", ") || "None declared"}
          </strong>
        </p>
      </div>
    </section>
  );
}
