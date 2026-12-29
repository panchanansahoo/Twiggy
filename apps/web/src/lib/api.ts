function parseBaseUrl(value: string) {
  const url = new URL(value);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
      url.search || url.hash) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL must be a public HTTP(S) base URL.");
  }
  return url.href.replace(/\/+$/, "");
}

export const apiBase = parseBaseUrl(
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000",
);

export type ProbeResult = {
  status: "online" | "waking" | "unavailable" | "unknown";
  duration?: number;
};

export type TrustSnapshot = {
  mcp_tool_count: number;
  restaurants: number;
  open_now_restaurants: number;
};

async function probe(path: "/health" | "/ready", signal: AbortSignal): Promise<ProbeResult> {
  const started = performance.now();
  try {
    const response = await fetch(apiBase + path, {
      cache: "no-store",
      credentials: "omit",
      signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    });
    const duration = Math.round(performance.now() - started);
    if (response.status === 502 || response.status === 504) {
      return { status: "waking", duration };
    }
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      return response.status === 503 || response.ok
        ? { status: "waking", duration }
        : { status: path === "/health" ? "unavailable" : "unknown", duration };
    }
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "status" in body) {
      if (path === "/health" && response.ok && body.status === "ok") {
        return { status: "online", duration };
      }
      if (path === "/ready" && "database" in body) {
        if (response.ok && body.status === "ready" && body.database === "ok") {
          return { status: "online", duration };
        }
        if (response.status === 503 && body.status === "not_ready" && body.database === "unavailable") {
          return { status: "unavailable", duration };
        }
      }
    }
    if (response.status === 503) {
      return { status: "waking", duration };
    }
  } catch (error) {
    if (error instanceof Error && error.name === "TimeoutError") {
      return { status: "waking" };
    }
    // Browser connectivity and CORS errors cannot establish database health.
  }
  return { status: path === "/health" ? "unavailable" : "unknown" };
}

async function probeSummary(signal: AbortSignal): Promise<TrustSnapshot | null> {
  try {
    const response = await fetch(apiBase + "/api/trust/summary", {
      cache: "no-store",
      credentials: "omit",
      signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    if (
      typeof body === "object" &&
      body !== null &&
      "mcp_tool_count" in body &&
      "restaurants" in body &&
      "open_now_restaurants" in body &&
      typeof body.mcp_tool_count === "number" &&
      typeof body.restaurants === "number" &&
      typeof body.open_now_restaurants === "number"
    ) {
      return {
        mcp_tool_count: body.mcp_tool_count,
        restaurants: body.restaurants,
        open_now_restaurants: body.open_now_restaurants,
      };
    }
  } catch {
    /* Non-fatal: summary metadata is supplemental to core health probes. */
  }
  return null;
}

export async function checkServices({ signal }: { signal: AbortSignal }) {
  const [api, database, summary] = await Promise.all([
    probe("/health", signal),
    probe("/ready", signal),
    probeSummary(signal),
  ]);
  return { api, database, summary, checkedAt: new Date().toLocaleTimeString() };
}
