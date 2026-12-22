"use client";

import Link from "next/link";
import { use, useState } from "react";

import { CheckerBand, Mascot, Pill } from "@/components/ds";
import { ORDER_STEPS, isOver, useOrder } from "@/lib/use-order";

export function Tracker({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { order, setOrder, error, setError } = useOrder(id);
  const [cancelling, setCancelling] = useState(false);

  async function cancel() {
    setCancelling(true);
    const res = await fetch(`/api/orders/${id}/cancel`, { method: "POST" });
    const body = await res.json().catch(() => null);
    if (res.ok) setOrder(body);
    else setError(body?.detail ?? "Couldn't cancel the order.");
    setCancelling(false);
  }

  const done = order && isOver(order.status);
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
                {ORDER_STEPS.map(([s, label]) => {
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
