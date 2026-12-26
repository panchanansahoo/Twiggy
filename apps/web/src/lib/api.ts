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
  status: "online" | "unavailable" | "unknown";
  duration?: number;
};

async function probe(path: "/health" | "/ready", signal: AbortSignal): Promise<ProbeResult> {
  const started = performance.now();
  try {
    const response = await fetch(apiBase + path, {
      cache: "no-store",
      credentials: "omit",
      signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
    });
    const body: unknown = await response.json();
    const duration = Math.round(performance.now() - started);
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
  } catch {
    // Browser connectivity and CORS errors cannot establish database health.
  }
  return { status: path === "/health" ? "unavailable" : "unknown" };
}

export async function checkServices({ signal }: { signal: AbortSignal }) {
  const [api, database] = await Promise.all([probe("/health", signal), probe("/ready", signal)]);
  return { api, database, checkedAt: new Date().toLocaleTimeString() };
}
