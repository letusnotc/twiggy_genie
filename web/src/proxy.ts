/* Optimistic gate: no session cookie means no chat or order pages. The backend still checks the
   token on every call; this only saves a round trip for signed-out visitors. */
import { type NextRequest, NextResponse } from "next/server";

export function proxy(request: NextRequest) {
  const signedIn = request.cookies.has("tg_session");
  const { pathname } = request.nextUrl;
  if (!signedIn && pathname !== "/login") {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  if (signedIn && pathname === "/login") {
    return NextResponse.redirect(new URL("/chat", request.url));
  }
}

export const config = { matcher: ["/chat", "/profile", "/analysis", "/orders", "/orders/:path*", "/login"] };
