"use client";
import { type ReactNode, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ChevronDown,
  MapPin,
  UserRound,
  ShoppingBag,
  Compass,
  ReceiptText,
  WifiOff,
  Check,
  Users,
} from "lucide-react";
import { Logo, Spark } from "./brand";
import { useShop } from "@/app/providers";
import { cities, quantity, explain, money } from "@/lib/shop";
import { Dialog, Notice } from "./common";
import { CartPanel } from "./cart";
import { buttonVariants } from "./ui/button";

export function Location() {
  const { profile, guest, cart } = useShop();
  const router = useRouter();
  const [open, show] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const city = profile?.city || "Bengaluru";
  const guestMode = !profile || profile.is_evaluation;
  async function select(place: string) {
    if (place === city) {
      show(false);
      return;
    }
    setBusy(true);
    try {
      await guest(place);
      router.push("/");
      show(false);
    } catch (e) {
      setErr(explain(e));
      setBusy(false);
    }
  }
  return (
    <>
      <button
        className="location"
        onClick={() => show(true)}
        aria-label={"Deliver to " + city + ", change location"}
      >
        <MapPin size={19} />
        <span>{city}</span>
        <ChevronDown size={15} />
      </button>
      {open && (
        <Dialog title="Delivery location" onClose={() => show(false)}>
          {guestMode ? (
            <>
              <p className="muted mb-4">
                Guest orders use a simulated address. Changing cities starts a
                new guest session with a separate cart and history.
              </p>
              {quantity(cart) > 0 && (
                <Notice>
                  Finish your current order before switching cities.
                </Notice>
              )}
              {cities.map((c) => (
                <button
                  className="row-btn"
                  disabled={busy || !!quantity(cart)}
                  key={c}
                  onClick={() => select(c)}
                >
                  {c}
                  {c === city && <Check />}
                </button>
              ))}
              <Link
                href="/login"
                className="text-link"
                onClick={() => show(false)}
              >
                Sign in for saved addresses
              </Link>
            </>
          ) : (
            <>
              <p className="mb-4">
                {profile.delivery_address || "No default address"}, {city}
              </p>
              <Link
                className="text-link"
                href="/addresses"
                onClick={() => show(false)}
              >
                Manage addresses
              </Link>
            </>
          )}
          {err && <Notice>{err}</Notice>}
        </Dialog>
      )}
    </>
  );
}
function StartupNotice() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, []);
  return slow ? (
    <div role="status" className="offline">
      Connecting to Twiggy. The first visit can take about a minute.
    </div>
  ) : null;
}

export function Frame({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { profile, pending, offline, error, drawer, setDrawer, cart, reload } =
    useShop();
  if (path === "/status") return children;
  const chat = path === "/genie";
  const member = profile && !profile.is_evaluation;
  const count = quantity(cart);
  const links = [
    { href: "/", label: "Home", icon: <Compass size={21} /> },
    { href: "/genie", label: "Ask Genie", icon: <Spark size={21} /> },
    { href: "/groups", label: "Groups", icon: <Users size={20} /> },
    { href: "/orders", label: "Orders", icon: <ReceiptText size={20} /> },
  ];
  const nav = links.map((l) => (
    <Link
      key={l.href}
      href={l.href}
      aria-current={path === l.href ? "page" : undefined}
    >
      {l.icon}
      {l.label}
    </Link>
  ));
  const bag = (
    <button
      className="bag"
      aria-label={"Cart " + count + (count === 1 ? " item" : " items")}
      onClick={() => setDrawer(true)}
    >
      <ShoppingBag size={20} />
      <span>Cart</span> {count > 0 && <b>{count}</b>}
    </button>
  );
  return (
    <>
      {!chat && (
        <header className="topbar">
          <div className="wrap">
            <Logo />
            <Location />
            <nav aria-label="Main" className="desktop-nav">
              {nav}
            </nav>
            <Link
              className="account"
              aria-label={member ? profile.name + " profile" : "Sign in"}
              href={member ? "/profile" : "/login"}
            >
              <UserRound size={20} />
              <span>{member ? profile.name.split(" ")[0] : "Sign in"}</span>
            </Link>
            {bag}
          </div>
        </header>
      )}
      {pending && !offline && !error && <StartupNotice />}
      {offline && (
        <div role="alert" className="offline">
          <WifiOff size={16} /> You’re offline. Changes need a connection.
        </div>
      )}
      {error && (
        <div className="wrap">
          <Notice retry={reload}>{error}</Notice>
        </div>
      )}
      {children}
      {!chat && (
        <footer className="wrap footer">
          <Logo />
          <p>Simulated orders · Food images are illustrative</p>
          <Link href="/trust">Safety lab</Link>
          <Link href="/mcp-guide">MCP guide</Link>
          <Link href="/status">Service status</Link>
        </footer>
      )}
      <nav className="bottom-nav" aria-label="Mobile">
        {nav}
        <Link href={member ? "/profile" : "/login"}>
          <UserRound size={21} />
          {member ? "Profile" : "Sign in"}
        </Link>
      </nav>
      {!!count && !["/cart", "/checkout", "/orders"].includes(path) && (
        <button
          className={"float-cart" + (chat ? " in-chat" : "")}
          onClick={() => setDrawer(true)}
        >
          <ShoppingBag size={18} />
          {count} {count === 1 ? "item" : "items"} · {money(cart!.total_paise)}
          <strong>View cart →</strong>
        </button>
      )}
      {drawer && !chat && (
        <Dialog title="Your cart" onClose={() => setDrawer(false)}>
          <CartPanel onClose={() => setDrawer(false)} />
        </Dialog>
      )}
    </>
  );
}
export function SignIn() {
  return (
    <main className="narrow block-card">
      <h1>Sign in to continue</h1>
      <p className="muted my-4">
        Your saved details and orders are linked to your account.
      </p>
      <Link className={buttonVariants()} href="/login">
        Sign in
      </Link>
    </main>
  );
}
