import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, BookOpen, ShoppingBag, Bike } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { ServiceStatus } from "@/components/service-status";
import { apiBase } from "@/lib/api";
import { version } from "../../../package.json";

export default function Home() {
  return (
    <>
      <header className="border-b bg-card">
        <div className="page-width flex h-18 items-center justify-between sm:h-21">
          <div className="flex items-center gap-2.5 text-xl font-extrabold tracking-[-0.055em] sm:text-2xl">
            <Image src="/icon.svg" width="40" height="40" alt="" unoptimized />
            <span>Twiggy <span className="text-brand">Genie</span></span>
          </div>
          <nav className="flex items-center sm:gap-2">
          <Link className={buttonVariants({ variant: "ghost", className: "px-2.5" })} href="/orders" aria-label="Orders">
            <Bike aria-hidden /><span className="hidden sm:inline">Orders</span>
          </Link>
          <Link className={buttonVariants({ variant: "ghost", className: "px-2.5" })} href="/checkout" aria-label="Checkout">
            <ShoppingBag aria-hidden /><span className="hidden sm:inline">Checkout</span>
          </Link>
          <a
            className={buttonVariants({ variant: "ghost", className: "-mr-2 px-2.5" })}
            aria-label="API docs"
            href={apiBase + "/docs"}
            rel="noreferrer"
            target="_blank"
          >
            <BookOpen aria-hidden /><span className="hidden min-[370px]:inline">API docs</span> <ArrowUpRight aria-hidden className="hidden sm:block" />
          </a>
          </nav>
        </div>
      </header>
      <main className="page-width">
        <ServiceStatus />
      </main>
      <footer className="page-width mt-auto flex justify-between py-7 text-xs font-medium text-muted-foreground">
        <span>Twiggy Genie</span><span className="font-mono">v{version}</span>
      </footer>
    </>
  );
}
