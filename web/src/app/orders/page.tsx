import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { Mascot, pillClass } from "@/components/ds";
import { type User, backend, sessionToken } from "@/lib/backend";

export const metadata: Metadata = { title: "Your orders · Twiggy" };

type Order = {
  id: string;
  status: string;
  restaurant_name: string;
  items: { name: string; quantity: number }[];
  total: number;
  placed_at: string;
};

const STATUS_STYLE: Record<string, string> = {
  DELIVERED: "bg-grove text-cream-light",
  CANCELLED: "bg-ink/10 text-ink/70",
};

export default function OrdersPage() {
  return (
    <Suspense fallback={<Mascot name="rider" className="wobble mx-auto mt-24 h-auto w-40" />}>
      <OrdersLoader />
    </Suspense>
  );
}

async function OrdersLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const [me, res] = await Promise.all([backend("/api/me", { token }), backend("/api/orders", { token })]);
  if (me.status === 401 || res.status === 401) redirect("/signout");
  if (!me.ok || !res.ok) throw new Error(`backend unavailable (${me.status}/${res.status})`);
  const orders = (await res.json()) as Order[];

  return (
    <AppShell user={(await me.json()) as User}>
      <div className="mx-auto max-w-3xl px-4 py-8 md:px-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="font-display text-4xl font-black">Your orders</h1>
          {orders.length > 0 && <Link href="/analysis" className={pillClass("grove")}>Analyse my orders</Link>}
        </div>
        {orders.length === 0 ? (
          <div className="mt-10 text-center">
            <Mascot name="rider" className="mx-auto h-auto w-40" />
            <p className="mt-4">No orders yet.</p>
            <Link href="/chat" className="mt-2 inline-block font-bold text-grove underline underline-offset-2">
              Ask Genie for something →
            </Link>
          </div>
        ) : (
          <ul className="mt-6 space-y-4">
            {orders.map((o) => (
              <li key={o.id}>
                <Link
                  href={`/orders/${o.id}`}
                  className="block rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-5 shadow-[4px_4px_0_var(--color-ink)] transition hover:-translate-y-0.5"
                >
                  <div className="flex items-start justify-between gap-4">
                    <div className="min-w-0">
                      <p className="font-display text-lg font-bold">{o.restaurant_name}</p>
                      <p className="truncate text-sm text-ink/70">{o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</p>
                    </div>
                    <span className={`shrink-0 rounded-full border-2 border-ink px-3 py-0.5 text-[11px] font-bold ${STATUS_STYLE[o.status] ?? "bg-mustard"}`}>
                      {o.status.replace(/_/g, " ").toLowerCase()}
                    </span>
                  </div>
                  <p className="mt-3 flex justify-between text-sm">
                    <span className="text-ink/70">
                      {new Date(o.placed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" })}
                    </span>
                    <span className="font-bold">₹{o.total}</span>
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </AppShell>
  );
}
