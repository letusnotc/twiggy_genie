"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { logout } from "@/app/actions";
import { Mascot, Pill } from "@/components/ds";
import type { Cart, CartLine, User } from "@/lib/backend";
import { sseParser } from "@/lib/sse";

type Preview = {
  confirmation_id: string;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  eta_minutes: number;
  deliver_to: string;
  requires_high_value_ack: boolean;
};
type Order = { id: string; restaurant_name: string; total: number; eta_minutes_remaining: number; status: string };
type Stats = { tool_calls: number; cost_inr: number; latency_ms: number; input_tokens: number; output_tokens: number };

type Entry =
  | { kind: "user"; text: string }
  | { kind: "genie"; text: string; streaming?: boolean }
  | { kind: "tool"; name: string; args: unknown; ok?: boolean; data?: unknown }
  | { kind: "preview"; preview: Preview; settled: boolean }
  | { kind: "ask_confirm"; question: string; settled: boolean }
  | { kind: "order"; order: Order }
  | { kind: "error"; text: string }
  | { kind: "stats"; stats: Stats };

const SUGGESTIONS = [
  "Something spicy under ₹300 that arrives in 30 minutes",
  "A light lunch, nothing fried",
  "Paneer for two, not too spicy",
];

const DIET_LABEL = { veg: "Veg", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Non-veg" } as const;
const CONV_KEY = "tg_conversation"; // the open chat, so a page reload can restore it

export function Chat({ user, initialCart }: { user: User; initialCart: Cart }) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [cart, setCart] = useState(initialCart);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const conversation = useRef<string | null>(null);
  const sending = useRef(false); // set synchronously: a double click can't send twice
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const id = localStorage.getItem(CONV_KEY);
    if (!id) return;
    let live = true;
    fetch(`/api/chat/${id}`).then(async (res) => {
      if (!live) return;
      if (!res.ok) return localStorage.removeItem(CONV_KEY); // expired, or another user's
      const conv: { messages: { role: "user" | "genie"; text: string }[] } = await res.json();
      conversation.current = id;
      setEntries(conv.messages.map((m) => ({ kind: m.role, text: m.text })));
    });
    return () => {
      live = false;
    };
  }, []);

  function newChat() {
    localStorage.removeItem(CONV_KEY);
    conversation.current = null;
    setEntries([]);
  }

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [entries]);

  const update = (fn: (e: Entry[]) => Entry[]) => setEntries((prev) => fn(prev));
  const settlePreviews = (e: Entry[]) =>
    e.map((x) => (x.kind === "preview" || x.kind === "ask_confirm" ? { ...x, settled: true } : x));

  async function send(body: { message?: string; action?: "confirm" | "cancel" }) {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    if (body.message) update((e) => [...settlePreviews(e), { kind: "user", text: body.message! }]);
    if (body.action) update(settlePreviews);
    let skipNextText = false; // the preview/order cards already show what the closing text says
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...body, conversation_id: conversation.current ?? undefined }),
      });
      // /signout is a route handler (clears the httpOnly cookie), so it needs a full navigation
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      if (res.status === 401) return void (window.location.href = "/signout");
      if (!res.ok || !res.body) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.detail ?? `Genie is unavailable (${res.status})`);
      }
      const feed = sseParser();
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        for (const { event, data } of feed(value)) {
          const d = JSON.parse(data);
          switch (event) {
            case "conversation":
              conversation.current = d.id;
              localStorage.setItem(CONV_KEY, d.id);
              break;
            case "text_delta":
              update((e) => {
                const last = e.at(-1);
                return last?.kind === "genie" && last.streaming
                  ? [...e.slice(0, -1), { ...last, text: last.text + d.text }]
                  : [...e, { kind: "genie", text: d.text, streaming: true }];
              });
              break;
            case "text":
              if (skipNextText) skipNextText = false;
              else update((e) => [...e, { kind: "genie", text: d.text }]);
              break;
            case "tool_call":
              update((e) => [...e, { kind: "tool", name: d.name, args: d.args }]);
              break;
            case "tool_result":
              update((e) => {
                const i = e.findLastIndex((x) => x.kind === "tool" && x.name === d.name && x.ok === undefined);
                return i < 0 ? e : e.map((x, j) => (j === i ? { ...x, ok: d.ok, data: d.data } : x));
              });
              break;
            case "cart":
              setCart(d.cart);
              break;
            case "confirm_action":
              skipNextText = true;
              update((e) => [...settlePreviews(e), { kind: "ask_confirm", question: d.question, settled: false }]);
              break;
            case "preview":
              skipNextText = true;
              update((e) => [...settlePreviews(e), { kind: "preview", preview: d.preview, settled: false }]);
              break;
            case "order":
              skipNextText = true;
              update((e) => [...settlePreviews(e), { kind: "order", order: d.order }]);
              setCart((c) => ({ ...c, items: [], item_count: 0, total: 0, restaurant_id: null, restaurant_name: null, eta_minutes: null }));
              break;
            case "error":
              update((e) => [...e, { kind: "error", text: d.message }]);
              break;
            case "done":
              update((e) => [...e.map((x) => (x.kind === "genie" ? { ...x, streaming: false } : x)), { kind: "stats", stats: d.stats }]);
              break;
          }
        }
      }
    } catch (err) {
      update((e) => [...e, { kind: "error", text: err instanceof Error ? err.message : "Something went wrong" }]);
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text) return;
    setInput("");
    void send({ message: text });
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-10 flex items-center justify-between border-b-[3px] border-ink bg-cream px-4 py-3 md:px-8">
        <Link href="/" className="font-display text-3xl font-black text-grove uppercase">
          Twiggy
        </Link>
        <div className="flex items-center gap-3 text-xs">
          <span className="hidden sm:inline">
            {user.name || user.email} · {DIET_LABEL[user.diet]} · {user.city}
            {user.allergens.length > 0 && ` · no ${user.allergens.join(", ").replace(/_/g, " ")}`}
          </span>
          <Pill className="px-4 py-1.5" onClick={newChat} disabled={busy}>New chat</Pill>
          <form action={logout} onSubmit={() => localStorage.removeItem(CONV_KEY)}>
            <Pill className="px-4 py-1.5">Log out</Pill>
          </form>
          <Link
            href="/profile"
            aria-label="Your profile"
            title="Your profile"
            className="grid size-9 place-items-center rounded-full border-2 border-ink bg-mustard hover:bg-tangerine focus-visible:outline-3 focus-visible:outline-mustard"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
              <circle cx="12" cy="8" r="4" />
              <path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" />
            </svg>
          </Link>
        </div>
      </header>

      <div className="mx-auto grid w-full max-w-6xl flex-1 gap-6 px-4 py-6 md:px-8 lg:grid-cols-[1fr_340px]">
        <section aria-label="Chat with Genie" className="flex min-h-0 flex-col">
          <ol aria-live="polite" className="flex-1 space-y-4">
            {entries.length === 0 && (
              <li className="py-8 text-center">
                <Mascot name="chai" priority className="wobble mx-auto h-auto w-36" />
                <p className="mt-4 font-script text-3xl text-grove">What are you craving?</p>
                <div className="mt-6 flex flex-wrap justify-center gap-2">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} onClick={() => send({ message: s })} className="rounded-full border-2 border-ink bg-cream-light px-4 py-2 text-sm hover:bg-mustard">
                      {s}
                    </button>
                  ))}
                </div>
              </li>
            )}
            {entries.map((e, i) => (
              <EntryView key={i} entry={e} busy={busy} onConfirm={() => send({ action: "confirm" })} onCancel={() => send({ action: "cancel" })} />
            ))}
            {busy && entries.at(-1)?.kind !== "genie" && (
              <li className="flex items-center gap-2 text-sm text-ink/60">
                <Mascot name="chai" className="h-8 w-auto animate-bounce" /> Genie is thinking…
              </li>
            )}
          </ol>
          <div ref={bottom} />
          <form onSubmit={submit} className="sticky bottom-0 mt-4 flex gap-2 bg-cream py-3">
            <label htmlFor="msg" className="sr-only">Message Genie</label>
            <input
              id="msg"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={2000}
              placeholder="Ask for anything… e.g. “make it two”"
              className="flex-1 rounded-full border-[3px] border-ink bg-cream-light px-5 py-3 text-sm focus-visible:outline-3 focus-visible:outline-mustard"
              autoComplete="off"
            />
            <Pill variant="grove" disabled={busy || !input.trim()}>Send</Pill>
          </form>
        </section>

        <CartPanel cart={cart} />
      </div>
    </div>
  );
}

function EntryView({ entry: e, busy, onConfirm, onCancel }: { entry: Entry; busy: boolean; onConfirm: () => void; onCancel: () => void }) {
  switch (e.kind) {
    case "user":
      return (
        <li className="ml-auto max-w-[80%] rounded-3xl rounded-br-md border-2 border-ink bg-grove px-4 py-2.5 text-sm text-cream-light">
          {e.text}
        </li>
      );
    case "genie":
      return (
        <li className="flex max-w-[85%] items-end gap-2">
          <Mascot name="chai" className="h-10 w-auto shrink-0" />
          <p className="rounded-3xl rounded-bl-md border-2 border-ink bg-cream-light px-4 py-2.5 text-sm whitespace-pre-line">{e.text}</p>
        </li>
      );
    case "tool":
      return (
        <li className="ml-12">
          <details className="group rounded-2xl border-2 border-dashed border-ink/40 px-3 py-1.5 text-xs">
            <summary className="cursor-pointer select-none">
              <span className="font-mono font-bold">{e.name}</span>{" "}
              {e.ok === undefined ? "…" : e.ok ? "✓" : "✗ refused"}
            </summary>
            <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-all text-[11px]">
              {JSON.stringify(e.args, null, 1)}
              {e.data !== undefined && `\n→ ${JSON.stringify(e.data, null, 1).slice(0, 1500)}`}
            </pre>
          </details>
        </li>
      );
    case "preview": {
      const p = e.preview;
      return (
        <li className="ml-12 max-w-md rounded-[var(--radius-card)] border-[3px] border-ink bg-mustard p-5 shadow-[4px_4px_0_var(--color-ink)]">
          <p className="font-script text-2xl">Confirm your order</p>
          <p className="mt-1 font-display text-lg font-bold">{p.restaurant_name}</p>
          <ul className="mt-2 space-y-1 text-sm">
            {p.items.map((i) => (
              <li key={i.dish_id} className="flex justify-between gap-4">
                <span>{i.quantity} × {i.name}</span>
                <span>₹{i.line_total}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 flex justify-between border-t-2 border-ink pt-2 font-bold">
            <span>Total</span>
            <span>₹{p.total}</span>
          </p>
          <p className="mt-1 text-xs">Arrives in about {p.eta_minutes} min · to {p.deliver_to || "your saved address"}</p>
          {p.requires_high_value_ack && (
            <p className="mt-2 text-xs font-bold">Above ₹2,000 or your budget: you&apos;ll be asked to confirm twice.</p>
          )}
          {!e.settled && (
            <div className="mt-4 flex gap-2">
              <Pill variant="grove" disabled={busy} onClick={onConfirm}>Yes, place it</Pill>
              <Pill disabled={busy} onClick={onCancel}>No</Pill>
            </div>
          )}
        </li>
      );
    }
    case "ask_confirm":
      return (
        <li className="ml-12 max-w-md rounded-[var(--radius-card)] border-[3px] border-ink bg-mustard p-4 shadow-[4px_4px_0_var(--color-ink)]">
          <p className="text-sm font-bold">{e.question}</p>
          {!e.settled && (
            <div className="mt-3 flex gap-2">
              <Pill variant="grove" disabled={busy} onClick={onConfirm}>Yes</Pill>
              <Pill disabled={busy} onClick={onCancel}>No</Pill>
            </div>
          )}
        </li>
      );
    case "order":
      return (
        <li className="ml-12 flex max-w-md items-center gap-4 rounded-[var(--radius-card)] border-[3px] border-ink bg-grove p-5 text-cream-light">
          <Mascot name="celebrate" className="h-24 w-auto" />
          <div>
            <p className="font-script text-2xl">Order placed!</p>
            <p className="text-sm">{e.order.restaurant_name} · ₹{e.order.total} · about {e.order.eta_minutes_remaining} min</p>
            <Link href={`/orders/${e.order.id}`} className="mt-2 inline-block text-sm font-bold underline underline-offset-2">
              Track your order →
            </Link>
          </div>
        </li>
      );
    case "error":
      return <li role="alert" className="ml-12 text-sm font-bold text-[#b3261e]">{e.text}</li>;
    case "stats":
      return (
        <li className="ml-12 text-[11px] text-ink/50">
          {e.stats.tool_calls} tool call{e.stats.tool_calls === 1 ? "" : "s"} · {e.stats.input_tokens + e.stats.output_tokens} tokens · ₹
          {e.stats.cost_inr.toFixed(2)} · {(e.stats.latency_ms / 1000).toFixed(1)}s
        </li>
      );
  }
}

function CartPanel({ cart }: { cart: Cart }) {
  return (
    <aside aria-label="Your cart" className="h-fit rounded-[var(--radius-card)] border-[3px] border-ink bg-cobalt p-5 text-cream-light lg:sticky lg:top-24">
      <p className="font-script text-3xl">Your cart</p>
      {cart.items.length === 0 ? (
        <div className="py-4 text-center">
          <Mascot name="thali" className="mx-auto h-28 w-auto" />
          <p className="mt-2 text-sm">Empty for now. Ask Genie for something tasty.</p>
        </div>
      ) : (
        <>
          <p className="mt-1 font-display font-bold">{cart.restaurant_name}</p>
          <ul className="mt-3 space-y-3">
            {cart.items.map((i) => (
              <li key={i.dish_id} className="text-sm">
                <div className="flex justify-between gap-3">
                  <span>{i.quantity} × {i.name}</span>
                  <span>₹{i.line_total}</span>
                </div>
                <div className="mt-1 flex gap-1">
                  <span className={`rounded-full border-2 border-cream-light px-2 text-[10px] font-bold uppercase ${i.veg_type === "nonveg" ? "bg-tangerine" : "bg-grove"}`}>
                    {i.veg_type}
                  </span>
                  {i.spice_level > 0 && <span aria-label={`spice ${i.spice_level} of 5`}>{"🌶️".repeat(Math.min(i.spice_level, 5))}</span>}
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-4 flex justify-between border-t-2 border-cream-light/40 pt-3 font-bold">
            <span>Total</span>
            <span>₹{cart.total}</span>
          </p>
          {cart.eta_minutes != null && <p className="text-xs text-cream/80">Arrives in about {cart.eta_minutes} min</p>}
        </>
      )}
    </aside>
  );
}
