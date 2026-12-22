"use client";

import { useEffect, useState } from "react";

import type { CartLine } from "@/lib/backend";

export type OrderStatus = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
export type LiveOrder = {
  id: string;
  status: OrderStatus;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  deliver_to: string;
  placed_at: string;
  eta_minutes_remaining: number;
  cancellable: boolean;
  timeline: { status: OrderStatus; at: string }[];
};

export const ORDER_STEPS: [OrderStatus, string][] = [
  ["PLACED", "Order placed"],
  ["ACCEPTED", "Restaurant accepted"],
  ["PREPARING", "Being prepared"],
  ["OUT_FOR_DELIVERY", "On the way"],
  ["DELIVERED", "Delivered"],
];
export const isOver = (s: OrderStatus) => s === "DELIVERED" || s === "CANCELLED";

/** The order, kept up to date by the server (SSE) until it is delivered or cancelled. */
export function useOrder(id: string) {
  const [order, setOrder] = useState<LiveOrder | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stream: EventSource;
    let retry: ReturnType<typeof setTimeout>;
    let live = true;
    const open = () => {
      stream = new EventSource(`/api/orders/${id}/events`);
      stream.addEventListener("order", (e) => {
        const o: LiveOrder = JSON.parse(e.data);
        setOrder(o);
        setError(null);
        if (isOver(o.status)) stream.close(); // else EventSource would reconnect forever
      });
      stream.onerror = async () => {
        // A dropped stream reconnects by itself; an error response closes it for good.
        if (stream.readyState !== EventSource.CLOSED) return;
        const status = await fetch(`/api/orders/${id}`).then((r) => r.status, () => 0);
        if (!live) return;
        if (status === 404) return setError("We couldn't find that order.");
        if (status === 401) return setError("Please log in again to see this order.");
        setError("Couldn't load the order. Retrying…");
        retry = setTimeout(open, 5000);
      };
    };
    open();
    return () => {
      live = false;
      clearTimeout(retry);
      stream.close();
    };
  }, [id]);

  return { order, setOrder, error, setError };
}
