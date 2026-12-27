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
    <section
      className="my-3 rounded-2xl border border-[#e6dfd5] bg-[#faf7f2] p-5"
      aria-label="Current delivery"
    >
      <div
        className="mb-4 flex flex-wrap items-center justify-between gap-2"
        role="status"
      >
        <h3>{labels[order.status]}</h3>
        {!finished && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#e7f6ec] px-2.5 py-0.5 text-xs font-bold text-[#146331]">
            <span className="size-1.5 rounded-full bg-[#16a34a]" aria-hidden />
            {connection}
          </span>
        )}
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
