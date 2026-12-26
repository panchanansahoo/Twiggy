import { OrderShell } from "@/components/order-shell";
import { Checkout } from "./checkout";

export const metadata = { title: "Checkout | Twiggy Genie" };

export default function CheckoutPage() {
  return <OrderShell><Checkout /></OrderShell>;
}
