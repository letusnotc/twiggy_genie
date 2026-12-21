/* Server-side access to the FastAPI backend. The bearer token lives only in an httpOnly cookie
   and is attached here; browser code never sees it. */
import "server-only";

import { cookies } from "next/headers";
import { connection } from "next/server";

export const SESSION_COOKIE = "tg_session";
export const BACKEND_URL = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

export async function sessionToken(): Promise<string | undefined> {
  // Signed-in pages are per request: stop prerendering here, before any backend call
  // (a new HTTP connection reads the clock, which Cache Components refuses while prerendering).
  await connection();
  return (await cookies()).get(SESSION_COOKIE)?.value;
}

export function backend(path: string, init: RequestInit & { token?: string } = {}): Promise<Response> {
  const { token, headers, ...rest } = init;
  return fetch(`${BACKEND_URL}${path}`, {
    ...rest,
    cache: "no-store",
    headers: {
      "content-type": "application/json",
      ...(token ? { authorization: `Bearer ${token}` } : {}),
      ...headers,
    },
  });
}

/** Human-readable message from a backend error body (FastAPI detail, 422 list, or commerce error). */
export function errorMessage(body: unknown, fallback = "Something went wrong"): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d) && d[0]?.msg) {
      const field = Array.isArray(d[0].loc) ? d[0].loc.at(-1) : "";
      return `${field ? `${field}: ` : ""}${String(d[0].msg).replace(/^Value error, /, "")}`;
    }
  }
  return fallback;
}

// Types mirrored from backend/app/commerce_schemas.py
export type CartLine = {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
};
export type Cart = {
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_open: boolean | null;
  items: CartLine[];
  item_count: number;
  total: number;
  eta_minutes: number | null;
};
export type User = {
  id: string;
  email: string | null;
  name: string;
  diet: "veg" | "jain" | "eggetarian" | "nonveg";
  allergens: string[];
  budget: number;
  address: string;
  city: string;
};
