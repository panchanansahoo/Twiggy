import { ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

export function OrderShell({ children }: { children: ReactNode }) {
  return (
    <main className="page-width py-7 sm:py-12">
      <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-[#c6ebd3] bg-[#e7f6ec] px-3.5 py-1.5 text-xs font-bold text-[#146331]">
        <ShieldCheck size={15} aria-hidden />
        Simulated order · No payment collected
      </div>
      {children}
    </main>
  );
}
