/* Allowlisted proxy from the browser to the backend. Adds the session token from the httpOnly
   cookie; anything not listed here is not reachable from the browser. */
import { type NextRequest, NextResponse } from "next/server";

import { backend, sessionToken } from "@/lib/backend";

const ALLOWED: [method: string, path: RegExp][] = [
  ["POST", /^chat$/],
  ["GET", /^cart$/],
  ["POST", /^cart\/items$/],
  ["PUT", /^cart\/items$/],
  ["GET", /^me$/],
  ["GET", /^insights$/],
  ["POST", /^insights\/story$/],
  ["GET", /^orders\/[0-9a-f-]{36}$/],
  ["GET", /^orders\/[0-9a-f-]{36}\/events$/],
  ["POST", /^orders\/[0-9a-f-]{36}\/cancel$/],
];
const MAX_BODY = 8 * 1024;

async function handle(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const path = (await params).path.join("/");
  if (!ALLOWED.some(([m, re]) => m === req.method && re.test(path))) {
    return NextResponse.json({ detail: "not found" }, { status: 404 });
  }
  // CSRF: the cookie is SameSite=Lax already; also refuse cross-origin writes outright.
  if (req.method !== "GET") {
    const origin = req.headers.get("origin");
    if (!origin || new URL(origin).host !== req.headers.get("host")) {
      return NextResponse.json({ detail: "cross-origin request refused" }, { status: 403 });
    }
  }
  const token = await sessionToken();
  if (!token) return NextResponse.json({ detail: "not signed in" }, { status: 401 });

  const body = req.method === "GET" ? undefined : await req.text();
  if (body && body.length > MAX_BODY) return NextResponse.json({ detail: "request too large" }, { status: 413 });

  const res = await backend(`/api/${path}${req.nextUrl.search}`, { method: req.method, body, token, signal: req.signal });
  // Stream the body straight through (chat and order tracking are Server-Sent Events).
  return new Response(res.body, {
    status: res.status,
    headers: {
      "content-type": res.headers.get("content-type") ?? "application/json",
      "cache-control": "no-store",
      ...(res.headers.get("content-type")?.startsWith("text/event-stream") ? { "x-accel-buffering": "no" } : {}),
    },
  });
}

export { handle as GET, handle as POST, handle as PUT };
