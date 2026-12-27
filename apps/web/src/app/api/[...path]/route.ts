import { NextRequest, NextResponse } from "next/server";
import { apiBase } from "@/lib/api";

const cookie = "twiggy_session";
const maxBodyBytes = 65_536;
export const maxDuration = 60;
const routes =
  /^(?:session|guest|trust\/(?:summary|evaluate)|auth\/(?:signup|login|logout)|profile|preferences(?:\/inferred)?|memories(?:\/[\da-f-]+)?|addresses(?:\/[\da-f-]+)?|restaurants(?:\/R\d{3}(?:\/menu)?)?|cart(?:\/items(?:\/[\da-f-]+)?)?|orders(?:\/(?:place|preview|[\da-f-]+(?:\/(?:track|cancel|events))?))?|groups(?:\/(?:join|[\da-f-]+(?:\/(?:restaurant|invites(?:\/[\da-f-]+)?|members\/[\da-f-]+|items(?:\/[\da-f-]+)?|lock|unlock|close|preview|place|events))?))?|chat(?:\/stream)?|conversations(?:\/(?:summaries|[\da-f-]+(?:\/summary)?))?)$/;
type Context = { params: Promise<{ path: string[] }> };

async function readBoundedBody(req: NextRequest): Promise<string | null> {
  const declared = req.headers.get("content-length");
  if (declared && (!/^\d+$/.test(declared) || Number(declared) > maxBodyBytes)) {
    return null;
  }
  if (!req.body) return "";
  const reader = req.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBodyBytes) {
        await reader.cancel().catch(() => undefined);
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder().decode(merged);
}

async function handle(req: NextRequest, context: Context) {
  const path = (await context.params).path.join("/");
  const origin = req.headers.get("origin");
  const forwardedProto = req.headers
    .get("x-forwarded-proto")
    ?.split(",", 1)[0]
    ?.trim()
    .toLowerCase();
  const effectiveProto =
    req.nextUrl.protocol === "https:"
      ? "https:"
      : forwardedProto === "https" || forwardedProto === "http"
        ? `${forwardedProto}:`
        : req.nextUrl.protocol;
  const secure = effectiveProto === "https:";
  const headers: Record<string, string> = {
    "Cache-Control": "no-store",
    "X-Accel-Buffering": "no",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
  };
  const fail = (status: number, code = "UNAVAILABLE") =>
    NextResponse.json(
      { error: { code } },
      {
        status,
        headers: status === 503 ? { ...headers, "Retry-After": "10" } : headers,
      },
    );
  if (!routes.test(path)) return fail(404);
  if (
    req.headers.get("x-twiggy") !== "web" ||
    (origin && origin !== effectiveProto + "//" + req.headers.get("host"))
  )
    return fail(403);
  const guest = path === "guest";
  const publicTrust = path.startsWith("trust/");
  const login = guest || path === "auth/signup" || path === "auth/login";
  const session = path === "session";
  const token = req.cookies.get(cookie)?.value;
  const base = process.env.TWIGGY_INTERNAL_URL || apiBase;
  const signal = session && req.method === "GET"
    ? AbortSignal.any([req.signal, AbortSignal.timeout(10_000)])
    : req.signal;
  if (session && !token) {
    // Warm the API with a read before the browser's one-shot guest POST.
    // A hosting provider may return a 200 HTML startup page instead of JSON.
    if (req.method === "GET") {
      try {
        const ready = await fetch(base + "/ready", {
          cache: "no-store",
          redirect: "error",
          signal,
        });
        if (ready.status === 429) return fail(429, "RATE_LIMITED");
        if (ready.status >= 400 && ready.status < 500)
          return fail(ready.status);
        const result = ready.ok ? await ready.json() : null;
        if (result?.status !== "ready" || result.database !== "ok")
          return fail(503, "BACKEND_STARTING");
      } catch {
        return req.signal.aborted
          ? fail(499, "REQUEST_ABORTED")
          : fail(503, "BACKEND_STARTING");
      }
    }
    return NextResponse.json(null, { headers });
  }
  if (!token && !login && !publicTrust) return fail(401);
  let body: string | undefined;
  if (req.method !== "GET" && req.method !== "HEAD") {
    const raw = await readBoundedBody(req);
    if (raw === null) return fail(413);
    body = raw;
  }
  const target = guest ? "eval/token" : session ? "profile" : path;
  const key = req.headers.get("idempotency-key");
  const auth: Record<string, string> = { "Content-Type": "application/json" };
  if (!login && !publicTrust && token) auth.Authorization = "Bearer " + token;
  if (key) auth["Idempotency-Key"] = key;
  if (req.headers.get("last-event-id"))
    auth["Last-Event-ID"] = req.headers.get("last-event-id")!;
  if (
    target === "chat/stream" ||
    /^(?:groups|orders)\/[\da-f-]+\/events$/.test(target)
  ) {
    auth.Accept = "text/event-stream";
    headers["Cache-Control"] = "no-store, no-transform";
  }
  if (target === "chat") auth.Accept = "application/x-ndjson";
  const address = base + "/api/" + target + req.nextUrl.search;
  try {
    const upstream = await fetch(address, {
      headers: auth,
      method: req.method,
      redirect: "error",
      cache: "no-store",
      signal,
      body,
    });
    if (login && upstream.ok) {
      const credentials = await upstream.json();
      const access = guest ? credentials.token : credentials.access_token;
      if (typeof access !== "string") return fail(502);
      let payload: Record<string, unknown> = { ok: true };
      if (guest || path === "auth/login" || path === "auth/signup") {
        try {
          const profileRes = await fetch(
            base + "/api/profile",
            {
              headers: {
                Authorization: "Bearer " + access,
                "Content-Type": "application/json",
              },
              cache: "no-store",
              redirect: "error",
              signal: req.signal,
            },
          );
          if (profileRes.ok) {
            payload = { ok: true, profile: await profileRes.json() };
          }
        } catch {
          /* Caller falls back to /api/session if profile fetch fails. */
        }
      }
      const res = NextResponse.json(payload, { headers });
      res.cookies.set(cookie, access, {
        path: "/api",
        httpOnly: true,
        sameSite: "strict",
        secure,
      });
      return res;
    }
    if (upstream.status !== 204) {
      headers["Content-Type"] =
        upstream.headers.get("content-type") || "application/json";
    }
    const response = new NextResponse(
      upstream.status === 204 ? null : upstream.body,
      {
        status: upstream.status,
        headers,
      },
    );
    if (
      (path === "auth/logout" && req.method === "POST" && upstream.ok) ||
      (upstream.status === 401 && !login && !publicTrust)
    ) {
      response.cookies.set(cookie, "", {
        path: "/api",
        httpOnly: true,
        sameSite: "strict",
        secure,
        maxAge: 0,
      });
    }
    return response;
  } catch {
    if (req.signal.aborted) {
      return fail(499, "REQUEST_ABORTED");
    }
    return fail(503, "BACKEND_STARTING");
  }
}

export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE };
