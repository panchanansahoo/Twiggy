import { NextRequest, NextResponse } from "next/server";
import { apiBase } from "@/lib/api";

const cookie = "twiggy_session";
const routes =
  /^(?:session|guest|trust\/(?:summary|evaluate)|auth\/(?:signup|login|logout)|profile|preferences(?:\/inferred)?|addresses(?:\/[\da-f-]+)?|restaurants(?:\/R\d{3}(?:\/menu)?)?|cart(?:\/items(?:\/[\da-f-]+)?)?|orders(?:\/(?:place|preview|[\da-f-]+(?:\/(?:track|cancel|events))?))?|groups(?:\/(?:join|[\da-f-]+(?:\/(?:restaurant|invites(?:\/[\da-f-]+)?|members\/[\da-f-]+|items(?:\/[\da-f-]+)?|lock|unlock|close|preview|place|events))?))?|chat(?:\/stream)?|conversations(?:\/[\da-f-]+)?)$/;
type Context = { params: Promise<{ path: string[] }> };

async function handle(req: NextRequest, context: Context) {
  const path = (await context.params).path.join("/");
  const origin = req.headers.get("origin");
  const secure = req.nextUrl.protocol === "https:";
  const fail = (status: number) =>
    NextResponse.json({ error: { code: "UNAVAILABLE" } }, { status });
  if (!routes.test(path)) return fail(404);
  if (
    req.headers.get("x-twiggy") !== "web" ||
    (origin && origin !== req.nextUrl.protocol + "//" + req.headers.get("host"))
  )
    return fail(403);
  const guest = path === "guest";
  const publicTrust = path.startsWith("trust/");
  const login = guest || path === "auth/signup" || path === "auth/login";
  const session = path === "session";
  const token = req.cookies.get(cookie)?.value;
  const headers: Record<string, string> = {
    "Cache-Control": "no-store",
    "X-Accel-Buffering": "no",
  };
  if (session && !token) return NextResponse.json(null, { headers });
  if (!token && !login && !publicTrust) return fail(401);
  const target = guest ? "eval/token" : session ? "profile" : path;
  const key = req.headers.get("idempotency-key");
  const auth: Record<string, string> = { "Content-Type": "application/json" };
  if (!login && !publicTrust && token) auth.Authorization = "Bearer " + token;
  if (key) auth["Idempotency-Key"] = key;
  if (req.headers.get("last-event-id"))
    auth["Last-Event-ID"] = req.headers.get("last-event-id")!;
  if (target === "chat/stream" || /^groups\/[\da-f-]+\/events$/.test(target)) {
    auth.Accept = "text/event-stream";
    headers["Cache-Control"] = "no-store, no-transform";
  }
  if (target === "chat") auth.Accept = "application/x-ndjson";
  const address =
    (process.env.TWIGGY_INTERNAL_URL || apiBase) +
    "/api/" +
    target +
    req.nextUrl.search;
  try {
    const upstream = await fetch(address, {
      headers: auth,
      method: req.method,
      redirect: "error",
      cache: "no-store",
      signal: req.signal,
      body: req.method === "GET" ? undefined : await req.text(),
    });
    if (login && upstream.ok) {
      const credentials = await upstream.json();
      const access = guest ? credentials.token : credentials.access_token;
      if (typeof access !== "string") return fail(502);
      let payload: Record<string, unknown> = { ok: true };
      if (guest || path === "auth/login" || path === "auth/signup") {
        try {
          const profileRes = await fetch(
            (process.env.TWIGGY_INTERNAL_URL || apiBase) + "/api/profile",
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
    headers["Content-Type"] =
      upstream.headers.get("content-type") || "application/json";
    const response = new NextResponse(upstream.body, {
      status: upstream.status,
      headers,
    });
    if (path === "auth/logout" || (upstream.status === 401 && !login && !publicTrust)) {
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
    return fail(503);
  }
}

export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE };
