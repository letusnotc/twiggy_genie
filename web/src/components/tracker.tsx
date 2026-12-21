"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";

import { CheckerBand, Mascot, Pill } from "@/components/ds";
import type { CartLine } from "@/lib/backend";

type Status = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
type Order = {
  id: string;
  status: Status;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  deliver_to: string;
  placed_at: string;
  eta_minutes_remaining: number;
  cancellable: boolean;
  timeline: { status: Status; at: string }[];
};

const STEPS: [Status, string][] = [
  ["PLACED", "Order placed"],
  ["ACCEPTED", "Restaurant accepted"],
  ["PREPARING", "Being prepared"],
  ["OUT_FOR_DELIVERY", "On the way"],
  ["DELIVERED", "Delivered"],
];
const POLL_MS = 5000; // shortcut: polling; switch to SSE for G3 live tracking

export function Tracker({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const [version, setVersion] = useState(0); // bump to refetch now (after cancelling)

  useEffect(() => {
    let live = true;
    const stop = () => clearInterval(t);
    const tick = () =>
      fetch(`/api/orders/${id}`).then(async (res) => {
        if (!live) return;
        if (res.ok) {
          const o: Order = await res.json();
          setOrder(o);
          setError(null);
          if (o.status === "DELIVERED" || o.status === "CANCELLED") stop();
        } else if (res.status === 404) {
          setError("We couldn't find that order.");
          stop();
        } else setError("Couldn't load the order. Retrying…");
      });
    const first = setTimeout(tick, 0);
    const t = setInterval(tick, POLL_MS);
    return () => {
      live = false;
      clearTimeout(first);
      clearInterval(t);
    };
  }, [id, version]);

  async function cancel() {
    setCancelling(true);
    const res = await fetch(`/api/orders/${id}/cancel`, { method: "POST" });
    if (!res.ok) setError((await res.json().catch(() => null))?.detail ?? "Couldn't cancel the order.");
    setVersion((v) => v + 1);
    setCancelling(false);
  }

  const done = order && (order.status === "DELIVERED" || order.status === "CANCELLED");
  const reached = new Set(order?.timeline.map((t) => t.status));

  return (
    <main className="min-h-dvh">
      <CheckerBand />
      <div className="mx-auto max-w-3xl px-6 py-10">
        <Link href="/chat" className="text-sm font-bold underline underline-offset-2">← Back to chat</Link>
        {error && <p role="alert" className="mt-4 text-sm font-bold text-[#b3261e]">{error}</p>}
        {order && (
          <>
            <div className="mt-6 flex flex-wrap items-center gap-6">
              <Mascot name={order.status === "DELIVERED" ? "celebrate" : order.status === "CANCELLED" ? "thali" : "rider"} priority className={`h-auto w-44 ${done ? "" : "wobble"}`} />
              <div>
                <p className="font-script text-3xl text-grove">
                  {order.status === "CANCELLED" ? "Order cancelled" : order.status === "DELIVERED" ? "Enjoy your meal!" : `Arriving in about ${order.eta_minutes_remaining} min`}
                </p>
                <p className="font-display text-xl font-bold">{order.restaurant_name}</p>
                <p className="text-sm">₹{order.total} · to {order.deliver_to || "your saved address"}</p>
              </div>
            </div>

            {order.status !== "CANCELLED" && (
              <ol aria-label="Order progress" className="mt-8 space-y-3">
                {STEPS.map(([s, label]) => {
                  const at = order.timeline.find((t) => t.status === s)?.at;
                  const current = order.status === s;
                  return (
                    <li key={s} className="flex items-center gap-3">
                      <span aria-hidden className={`grid size-7 place-items-center rounded-full border-2 border-ink text-xs font-bold ${reached.has(s) ? "bg-grove text-cream-light" : "bg-cream-light"}`}>
                        {reached.has(s) ? "✓" : ""}
                      </span>
                      <span className={current ? "font-bold" : reached.has(s) ? "" : "text-ink/50"}>{label}</span>
                      {at && <span className="text-xs text-ink/60">{new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>}
                    </li>
                  );
                })}
              </ol>
            )}

            <ul className="mt-8 space-y-1 rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-5 text-sm">
              {order.items.map((i) => (
                <li key={i.dish_id} className="flex justify-between">
                  <span>{i.quantity} × {i.name}</span>
                  <span>₹{i.line_total}</span>
                </li>
              ))}
            </ul>

            {order.cancellable && (
              <Pill className="mt-6" disabled={cancelling} onClick={cancel}>
                {cancelling ? "Cancelling…" : "Cancel order"}
              </Pill>
            )}
          </>
        )}
      </div>
    </main>
  );
}
