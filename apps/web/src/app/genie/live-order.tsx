import { Timeline, useOrderStream } from "../orders/tracker";
import { labels } from "../orders/client";
import { Notice } from "@/components/common";
import { arrival } from "../checkout/api";

export function LiveOrder({ id }: { id: string }) {
  const { order, error, connection, finished, setError, setAttempt } =
    useOrderStream("", id);
  if (error)
    return (
      <Notice
        retry={() => {
          setError("");
          setAttempt((n) => n + 1);
        }}
      >
        {error}
      </Notice>
    );
  if (!order) return <p role="status">Loading order…</p>;
  return (
    <section className="block-card my-3" aria-label="Current delivery">
      <div
        className="flex flex-wrap justify-between items-center gap-2 mb-4"
        role="status"
      >
        <h3>{labels[order.status]}</h3>
        {!finished && <span className="fine">{connection}</span>}
      </div>
      {!finished && order.estimated_delivery_time && (
        <p className="arrival mb-4">
          Estimated by {arrival(order.estimated_delivery_time)}
        </p>
      )}
      <Timeline order={order} />
    </section>
  );
}
