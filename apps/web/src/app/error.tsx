"use client";

import Link from "next/link";
import { AlertCircle, RefreshCw } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";

export default function ErrorPage({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main className="narrow block-card text-center space-y-4" role="alert">
      <div className="brand-icon mx-auto">
        <AlertCircle size={26} aria-hidden />
      </div>
      <span className="section-eyebrow">Unexpected error</span>
      <h1>Something went wrong</h1>
      <p className="muted mx-auto max-w-sm">
        This page ran into a problem. Try loading it again, or check your orders
        before repeating an action.
      </p>
      <div className="flex flex-wrap justify-center gap-3 pt-2">
        <Button onClick={reset} className="min-h-11 px-5">
          <RefreshCw size={16} aria-hidden /> Try again
        </Button>
        <Link
          href="/orders"
          className={buttonVariants({
            variant: "outline",
            className: "min-h-11 px-5",
          })}
        >
          Check orders
        </Link>
      </div>
    </main>
  );
}
