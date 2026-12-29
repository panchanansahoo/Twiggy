"use client";

import { useQuery } from "@tanstack/react-query";
import { Clock3, Database, RefreshCw, Server, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { checkServices, type ProbeResult } from "@/lib/api";
import { cn } from "@/lib/utils";

const statuses = {
  online: { label: "Connected", style: "bg-[#e6f7ec] text-[#17633e]", dot: "bg-[#219666]" },
  waking: { label: "Waking up", style: "bg-amber-50 text-amber-900", dot: "bg-amber-500" },
  unavailable: { label: "Unavailable", style: "bg-red-50 text-red-800", dot: "bg-red-600" },
  unknown: { label: "Unknown", style: "bg-amber-50 text-amber-900", dot: "bg-amber-600" },
  checking: { label: "Checking", style: "bg-muted text-muted-foreground", dot: "bg-[#8a7f74]" },
};

function Service({
  name, endpoint, icon: Icon, result,
}: {
  name: string;
  endpoint: string;
  icon: LucideIcon;
  result?: ProbeResult;
}) {
  const { label, style, dot } = statuses[result?.status ?? "checking"];
  return (
    <li className="flex items-center gap-3 px-4 py-5 sm:gap-4 sm:px-7 sm:py-6">
      <span className="rounded-2xl bg-muted p-2.5 text-primary sm:p-3">
        <Icon className="size-5 sm:size-6" strokeWidth={1.8} aria-hidden />
      </span>
      <div className="mr-auto">
        <h3 className="text-sm font-bold tracking-tight sm:text-base">{name}</h3>
        <code className="text-xs text-muted-foreground">GET {endpoint}</code>
      </div>
      {result?.duration !== undefined && (
        <span className="hidden text-sm font-medium text-muted-foreground tabular-nums sm:mr-4 sm:inline">
          <span className="sr-only">Response time </span>{result.duration} ms
        </span>
      )}
      <span className={cn("inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-bold sm:text-sm", style)}>
        <span className={cn("size-2 rounded-full", dot)} />{label}
      </span>
    </li>
  );
}

export function ServiceStatus() {
  const { data, isFetching, refetch } = useQuery({
    queryKey: ["services"],
    queryFn: checkServices,
    refetchInterval: 30_000,
    networkMode: "always",
    retry: false,
  });

  const online = data?.api.status === "online" && data.database.status === "online";
  const waking = data?.api.status === "waking" || data?.database.status === "waking";
  const headline = !data ? "Checking services" :
    online ? "API & database operational" :
    waking ? "Server waking up" :
    data.api.status !== "online" ? "API unreachable" :
    data.database.status === "unknown" ? "Readiness unknown" : "Database unavailable";

  return (
    <>
      <section
        aria-label="System status"
        className="relative mt-6 overflow-hidden rounded-[2rem] border border-[#ebd0b6] bg-gradient-to-br from-[#fff7ec] via-[#ffecd7] to-[#ffdcb9] shadow-[0_18px_46px_rgba(98,40,8,0.09),inset_0_1px_0_rgba(255,255,255,0.75)] sm:mt-11"
      >
        <div className="relative z-10 px-6 pt-7 sm:w-[56%] sm:p-9 md:p-12">
          <div className="flex items-center gap-2.5 text-[11px] font-extrabold tracking-[0.16em] uppercase">
            <span className={cn(
              "size-2.5 rounded-full ring-4",
              online ? "bg-[#139863] ring-[#139863]/15" :
                data ? "bg-[#d95a1c] ring-[#d95a1c]/15" : "bg-[#8a7f74] ring-[#8a7f74]/15"
            )} />
            System status
          </div>
          <h1
            aria-live="polite"
            className="mt-4 max-w-[11ch] text-[clamp(2.1rem,5.6vw,3.65rem)] leading-[1.08] font-extrabold tracking-[-0.055em] text-balance"
          >
            {headline}
          </h1>
          <p className="mt-4 text-sm font-medium text-[#655c50] tabular-nums sm:mt-6">
            {data ? `Last checked at ${data.checkedAt}` : "Contacting the API…"}
          </p>
        </div>
        <div
          aria-hidden
          className="ml-auto -mt-3 aspect-[5/3] w-[86%] max-w-[400px] bg-[url('/delivery.svg')] bg-contain bg-right-bottom bg-no-repeat sm:absolute sm:inset-y-0 sm:right-0 sm:mt-0 sm:h-full sm:w-[51%] sm:max-w-none"
        />
      </section>
      <section aria-labelledby="services" className="mt-8 sm:mt-11">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="services" className="text-[1.4rem] font-extrabold tracking-[-0.04em]">Services</h2>
          <Button variant="outline" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={isFetching ? "motion-safe:animate-spin" : ""} aria-hidden />
            {isFetching ? "Checking" : "Check again"}
          </Button>
        </div>
        <ul className="divide-y overflow-hidden rounded-3xl border bg-card shadow-[0_3px_10px_#30281404]">
          <Service name="Backend API" endpoint="/health" icon={Server} result={data?.api} />
          <Service name="PostgreSQL" endpoint="/ready" icon={Database} result={data?.database} />
        </ul>
        <p className="mt-4 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium text-muted-foreground">
          <Clock3 aria-hidden className="size-3.5" />
          <span>
            Checks API &amp; database probes automatically every 30 seconds
            {data?.summary
              ? ` · ${data.summary.mcp_tool_count} MCP tools · ${data.summary.open_now_restaurants}/${data.summary.restaurants} restaurants open now (IST)`
              : ""}
            . Chat LLM mode is checked inside Genie.
          </span>
        </p>
      </section>
    </>
  );
}
