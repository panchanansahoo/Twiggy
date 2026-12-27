import Link from "next/link";
import { Compass, Home } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { Spark } from "@/components/brand";

export default function NotFound() {
  return (
    <main className="narrow block-card text-center space-y-4">
      <div className="brand-icon mx-auto">
        <Compass size={26} aria-hidden />
      </div>
      <span className="section-eyebrow">Error 404</span>
      <h1>Page not found</h1>
      <p className="muted mx-auto max-w-sm">
        We couldn’t find that page. Head back to local menus or ask Genie for
        meal ideas.
      </p>
      <div className="flex flex-wrap justify-center gap-3 pt-2">
        <Link href="/" className={buttonVariants({ className: "min-h-11 px-5" })}>
          <Home size={16} aria-hidden /> Back home
        </Link>
        <Link
          href="/genie"
          className={buttonVariants({
            variant: "outline",
            className: "min-h-11 px-5",
          })}
        >
          <Spark size={15} /> Ask Genie
        </Link>
      </div>
    </main>
  );
}
