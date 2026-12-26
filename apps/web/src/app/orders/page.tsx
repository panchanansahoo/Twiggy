import { OrderShell } from "@/components/order-shell";
import { Orders } from "./orders";

export const metadata = { title: "Orders | Twiggy Genie" };

export default function OrdersPage() {
  return <OrderShell><Orders /></OrderShell>;
}
