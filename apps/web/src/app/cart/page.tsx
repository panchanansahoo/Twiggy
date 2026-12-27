import { CartPanel } from "@/components/cart";
export default function Page() {
  return (
    <main className="narrow block-card">
      <span className="section-eyebrow">Your bag</span>
      <h1 className="mb-2">Your cart</h1>
      <CartPanel />
    </main>
  );
}
