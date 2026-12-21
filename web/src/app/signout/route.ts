/* Clears a stale session cookie (expired or revoked token) and returns to login. */
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { SESSION_COOKIE } from "@/lib/backend";

export async function GET() {
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/login");
}
