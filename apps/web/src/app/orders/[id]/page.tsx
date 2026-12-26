"use client";
import { useParams, useRouter } from "next/navigation";
import { Tracker } from "../tracker";
import { OrderShell } from "@/components/order-shell";
export default function TrackingPage() {
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  return (
    <OrderShell>
      <Tracker
        id={id}
        token=""
        backLabel="All orders"
        onBack={() => router.push("/orders")}
      />
    </OrderShell>
  );
}
