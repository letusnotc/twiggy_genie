"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Mascot, Pill, Underline } from "@/components/ds";
import type { Cart, User } from "@/lib/backend";
import { type Entry, HIDES_NEXT_TEXT, type Order, groupSteps, reduce, rememberChat, settlePreviews } from "@/lib/chat-events";
import { sseParser } from "@/lib/sse";
import { browserTimeZone } from "@/lib/time-zone";
import { ORDER_STEPS, useOrder } from "@/lib/use-order";

export type Usual = { restaurant_name: string; times_ordered: number; can_reorder: boolean };
export type Pick = { dish_id: string; name: string; restaurant_name: string; price: number; rating: number; eta_minutes: number; veg_type: string };

export type Meal = "breakfast" | "lunch" | "snacks" | "dinner" | "late-night";
type Chip = [emoji: string, label: string, prompt: string];

const FOR_MEAL: Record<Meal, { title: string; emoji: string; when: string }> = {
  breakfast: { title: "Good morning picks", emoji: "🌅", when: "for breakfast" },
  lunch: { title: "Lunch picks", emoji: "🍛", when: "for lunch" },
  snacks: { title: "Tea-time picks", emoji: "☕", when: "with my chai" },
  dinner: { title: "Dinner picks", emoji: "🍲", when: "for dinner" },
  "late-night": { title: "Late-night picks", emoji: "🌙", when: "tonight" },
};
/** Chips for this hour, from dishes this user can really order near them. */
const mealChips = (meal: Meal, dishes: string[]): Chip[] =>
  dishes.map((d) => {
    const ask = `${d.split(" (")[0]} ${FOR_MEAL[meal].when}`;
    return [FOR_MEAL[meal].emoji, ask, ask];
  });
const ANY_TIME: Chip[] = [
  ["🌶️", "Something spicy under ₹300", "Something spicy under ₹300 that arrives in 30 minutes"],
  ["⚡", "Fastest delivery", "What can reach me fastest right now?"],
  ["🗣️", "Hinglish mein bolo", "Mujhe kuch teekha aur sasta khaana hai"],
];

// What Genie is doing, read from the tools it calls. Diet, allergies and budget are checked in code at each step.
const STEPS = [
  { key: "search", label: "Search", doing: "searching", tools: ["search_restaurants", "get_menu", "get_usual"] },
  { key: "cart", label: "Cart", doing: "filling your cart", tools: ["add_to_cart", "update_cart_item", "view_cart", "clear_cart"] },
  { key: "preview", label: "Preview", doing: "checking and pricing it", tools: ["preview_order"] },
  { key: "order", label: "Order", doing: "placing the order", tools: [] as string[] },
];

/** How far the latest turn got: -1 none, else the index into STEPS. */
function stageOf(entries: Entry[]): number {
  const start = entries.findLastIndex((e) => e.kind === "user");
  let stage = -1;
  for (const e of entries.slice(start + 1)) {
    if (e.kind === "order") stage = 3;
    else if (e.kind === "preview") stage = Math.max(stage, 2);
    else if (e.kind === "tool") stage = Math.max(stage, STEPS.findIndex((s) => s.tools.includes(e.name)));
  }
  return stage;
}

const toolName = (name: string) => name.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

// Commerce errors come back as {"error": code, "detail": message}.
const errText = (body: unknown, fallback: string): string => {
  const d = (body as { detail?: unknown } | null)?.detail;
  return typeof d === "string" ? d : fallback;
};

export function Chat({
  user, initialCart, picks, meal, usual, initialEntries, initialConversation,
}: { user: User; initialCart: Cart; picks: Pick[]; meal: Meal | null; usual: Usual | null; initialEntries: Entry[]; initialConversation: string | null }) {
  const [entries, setEntries] = useState<Entry[]>(initialEntries);
  const [cart, setCart] = useState(initialCart);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [cartError, setCartError] = useState("");
  const router = useRouter();
  const conversation = useRef<string | null>(initialConversation);
  const sending = useRef(false); // set synchronously: a double click can't send twice
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!initialConversation) rememberChat(null); // it was expired, another user's, or from before cards were kept
  }, [initialConversation]);

  function newChat() {
    rememberChat(null);
    conversation.current = null;
    setEntries([]);
    router.refresh(); // an order placed in this chat may have changed "your usual"
  }

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [entries]);

  const update = (fn: (e: Entry[]) => Entry[]) => setEntries((prev) => fn(prev));

  async function send(body: { message?: string; action?: "confirm" | "cancel" }) {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    if (body.message) update((e) => reduce(e, "user", { text: body.message }));
    if (body.action) update(settlePreviews);
    let skipNextText = false; // the preview/order cards already show what the closing text says
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...body, conversation_id: conversation.current ?? undefined, time_zone: browserTimeZone() }),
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
          if (event === "conversation") {
            conversation.current = d.id;
            rememberChat(d.id);
          } else if (event === "cart") {
            setCart(d.cart);
          } else if (event === "text" && skipNextText) {
            skipNextText = false;
          } else {
            if (HIDES_NEXT_TEXT.has(event)) skipNextText = true;
            if (event === "order") setCart((c) => ({ ...c, items: [], item_count: 0, total: 0, restaurant_id: null, restaurant_name: null, eta_minutes: null }));
            update((e) => reduce(e, event, d));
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

  // Manual cart edits go straight to the commerce API (profile rules still apply there).
  async function cartCall(method: "POST" | "PUT", dish_id: string, quantity: number) {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setCartError("");
    try {
      const res = await fetch("/api/cart/items", { method, headers: { "content-type": "application/json" }, body: JSON.stringify({ dish_id, quantity }) });
      const body = await res.json().catch(() => null);
      if (body?.error === "cart_has_other_restaurant")
        return setCartError(`Your cart has dishes from ${cart.restaurant_name}. Remove them first, or ask Genie to switch.`);
      if (!res.ok) return setCartError(errText(body, "Couldn't update your cart"));
      setCart(body as Cart);
      update(settlePreviews); // an older preview no longer matches the cart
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

  const stage = stageOf(entries);
  const chips = [...(meal ? mealChips(meal, picks.slice(3).map((p) => p.name)) : []), ...ANY_TIME];
  const suggestions: Chip[] = usual
    ? [
        usual.times_ordered > 1
          ? ["🔁", `Your usual from ${usual.restaurant_name}`, `My usual from ${usual.restaurant_name}, please`]
          : ["🔁", `Order again from ${usual.restaurant_name}`, `Same as last time from ${usual.restaurant_name}, please`],
        ...chips,
      ]
    : chips;
  const firstName = (user.name || "").split(" ")[0];

  return (
    <div className="mx-auto grid w-full max-w-7xl gap-6 px-4 py-6 md:px-8 lg:grid-cols-[1fr_320px]">
      <section aria-label="Chat with Genie" className="flex min-h-[calc(100dvh-120px)] flex-col">
        {entries.length === 0 ? (
          <div className="flex-1">
            <div className="flex items-center gap-4 2xl:gap-8">
              <Mascot name="chai" priority className="wobble h-auto w-28 shrink-0 2xl:w-52" />
              <div>
                <h1 className="font-display text-4xl leading-[0.95] font-extrabold text-grove 2xl:text-6xl">
                  Hungry{firstName && `, ${firstName}`}?
                </h1>
                <p className="mt-2 font-display text-xl font-bold 2xl:text-3xl">
                  Tell me what you&apos;re <Underline>craving</Underline>.
                </p>
              </div>
            </div>
            <p className="mt-4 max-w-xl text-sm text-ink/80">
              I&apos;m Genie. I find food that fits your diet, allergies and budget, build your cart, show you the total,
              and place the order only after you say yes.
            </p>
            <div className="mt-6 grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
              {suggestions.map(([emoji, label, prompt]) => (
                <button
                  key={label}
                  onClick={() => send({ message: prompt })}
                  disabled={busy}
                  className="flex items-center gap-3 rounded-full border-2 border-ink bg-cream-light px-5 py-3 text-left text-sm font-bold shadow-[3px_3px_0_var(--color-ink)] transition hover:-translate-y-0.5 hover:bg-mustard disabled:opacity-50"
                >
                  <span aria-hidden className="text-lg">{emoji}</span> {label}
                </button>
              ))}
            </div>
            <AgentSteps stage={-1} intro />
          </div>
        ) : (
          <>
            <div className="mb-4 flex items-center justify-between gap-3">
              <AgentSteps stage={stage} active={busy} />
              <Pill className="shrink-0 px-4 py-1.5" onClick={newChat} disabled={busy}>New chat</Pill>
            </div>
            <ol aria-live="polite" className="flex-1 space-y-4">
              {groupSteps(entries, busy).map((e, i) => (
                <EntryView key={i} entry={e} busy={busy} onConfirm={() => send({ action: "confirm" })} onCancel={() => send({ action: "cancel" })} />
              ))}
              {busy && entries.at(-1)?.kind !== "genie" && (
                <li className="flex items-center gap-2 text-sm text-ink/60">
                  <Mascot name="chai" className="h-8 w-auto animate-bounce" /> Genie is {stage >= 0 ? STEPS[stage].doing : "thinking"}…
                </li>
              )}
            </ol>
          </>
        )}
        <div ref={bottom} className="scroll-mb-28" />
        <form onSubmit={submit} className="sticky bottom-0 mt-4 bg-cream py-3">
          <div className="flex items-center gap-2 rounded-full border-[3px] border-ink bg-cream-light py-1.5 pr-1.5 pl-5 shadow-[4px_4px_0_var(--color-ink)] focus-within:outline-3 focus-within:outline-mustard">
            <span aria-hidden className="text-lg text-grove">✦</span>
            <label htmlFor="msg" className="sr-only">Message Genie</label>
            <input
              id="msg"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={2000}
              placeholder={entries.length ? "Ask for anything… e.g. “make it two”" : "Ask for anything… e.g. “paneer and a sweet for dinner”"}
              className="flex-1 bg-transparent py-2 text-sm outline-none"
              autoComplete="off"
            />
            <button
              disabled={busy || !input.trim()}
              aria-label="Send"
              className="grid size-11 place-items-center rounded-full border-2 border-ink bg-grove text-cream-light transition hover:bg-grove-dark disabled:opacity-40"
            >
              <svg viewBox="0 0 24 24" aria-hidden className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 12 20 4l-6 16-3-7-7-1Z" />
              </svg>
            </button>
          </div>
        </form>
      </section>

      <div className="space-y-6 lg:sticky lg:top-24 lg:h-fit">
        <CartPanel
          cart={cart}
          busy={busy}
          error={cartError}
          onQty={(id, q) => cartCall("PUT", id, q)}
          onPlace={() => send({ message: "Place my order" })}
        />
        {picks.length > 0 && <Picks title={meal ? FOR_MEAL[meal].title : "Recommended for you"} picks={picks.slice(0, 3)} busy={busy} onAdd={(id) => cartCall("POST", id, 1)} />}
      </div>
    </div>
  );
}

function AgentSteps({ stage, active, intro }: { stage: number; active?: boolean; intro?: boolean }) {
  const steps = (
    <ol aria-label="What Genie is doing" className="flex flex-wrap items-center gap-1 text-[11px] font-bold">
      {STEPS.map((s, i) => (
        <li key={s.key} className="flex items-center gap-1.5">
          {i > 0 && <span aria-hidden className="text-ink/40">→</span>}
          <span
            aria-current={i === stage ? "step" : undefined}
            className={`rounded-full border-2 px-2.5 py-0.5 ${i < stage || (i === stage && !active) ? "border-ink bg-grove text-cream-light" : i === stage ? "animate-pulse border-ink bg-mustard" : "border-ink/30 text-ink/60"}`}
          >
            {s.label}
          </span>
        </li>
      ))}
    </ol>
  );
  if (!intro) return steps;
  return (
    <div className="mt-8 flex flex-col gap-4 rounded-[var(--radius-card)] border-[3px] border-grove bg-cream-light p-5 2xl:flex-row 2xl:items-center 2xl:justify-between">
      <div className="max-w-xs">
        <p className="font-display text-xl font-bold text-grove">
          Agent mode <span className="ml-1 rounded-full bg-grove px-2 py-0.5 align-middle text-xs text-cream-light">ON</span>
        </p>
        <p className="mt-1 text-sm text-ink/80">Genie plans, searches, checks and orders end to end. Nothing is placed without your yes.</p>
      </div>
      {steps}
    </div>
  );
}

function Picks({ title, picks, busy, onAdd }: { title: string; picks: Pick[]; busy: boolean; onAdd: (dishId: string) => void }) {
  return (
    <section aria-label={title} className="rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-5">
      <p className="font-script text-2xl text-grove">{title}</p>
      <p className="text-xs text-ink/60">Good for right now, matching your profile</p>
      <ul className="mt-3 divide-y-2 divide-ink/10">
        {picks.map((p) => (
          <li key={p.dish_id} className="flex items-center gap-3 py-2.5">
            <span aria-label={p.veg_type} className={`size-3 shrink-0 rounded-sm border-2 ${p.veg_type === "nonveg" ? "border-[#b3261e] bg-[#b3261e]" : "border-grove bg-grove"}`} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-bold">{p.name}</p>
              <p className="truncate text-xs text-ink/70">
                {p.restaurant_name} · ★ {p.rating.toFixed(1)} · {p.eta_minutes} min · ₹{p.price}
              </p>
            </div>
            <button
              onClick={() => onAdd(p.dish_id)}
              disabled={busy}
              className="rounded-full border-2 border-ink px-3 py-1 text-xs font-bold hover:bg-mustard disabled:opacity-50"
            >
              Add
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function EntryView({ entry: e, busy, onConfirm, onCancel }: { entry: ReturnType<typeof groupSteps>[number]; busy: boolean; onConfirm: () => void; onCancel: () => void }) {
  switch (e.kind) {
    case "user":
      return (
        <li className="ml-auto w-fit max-w-[80%] rounded-3xl rounded-br-md border-2 border-ink bg-grove px-4 py-2.5 text-sm text-cream-light">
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
    case "steps":
      return (
        <li className="ml-12 max-w-md">
          <details open className="rounded-2xl border-2 border-dashed border-ink/40 px-4 py-2 text-xs">
            <summary className="cursor-pointer font-bold select-none">What Genie did</summary>
            <ul className="mt-1.5 space-y-1">
              {e.steps.map((s, i) => (
                <li key={i} className="flex gap-2">
                  <span aria-hidden className={`font-bold ${s.ok === false ? "text-[#b3261e]" : "text-grove"}`}>
                    {s.ok === undefined ? "…" : s.ok ? "✓" : "✗"}
                  </span>
                  {s.summary ?? toolName(s.name)}
                </li>
              ))}
            </ul>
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
      return <OrderCard placed={e.order} />;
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

/** The order's card: the server pushes each new status into it. */
function OrderCard({ placed }: { placed: Order }) {
  const { order } = useOrder(placed.id);
  const { status, eta_minutes_remaining: eta } = order ?? placed;
  const at = ORDER_STEPS.findIndex(([s]) => s === status);
  const title = status === "CANCELLED" ? "Order cancelled" : status === "DELIVERED" ? "Enjoy your meal!" : status === "PLACED" ? "Order placed!" : ORDER_STEPS[at][1];
  return (
    <li className="ml-12 flex max-w-md items-center gap-4 rounded-[var(--radius-card)] border-[3px] border-ink bg-grove p-5 text-cream-light">
      <Mascot name={status === "CANCELLED" ? "thali" : status === "OUT_FOR_DELIVERY" ? "rider" : "celebrate"} className="h-24 w-auto" />
      <div className="min-w-0 flex-1">
        <p role="status" className="font-script text-2xl">{title}</p>
        <p className="text-sm">
          {placed.restaurant_name} · ₹{placed.total}
          {at >= 0 && status !== "DELIVERED" && ` · about ${eta} min`}
        </p>
        {at >= 0 && (
          <div aria-hidden className="mt-3 flex gap-1">
            {ORDER_STEPS.map(([s], i) => (
              <span key={s} className={`h-2 flex-1 rounded-full border border-ink ${i <= at ? "bg-mustard" : "bg-cream-light/30"} ${i === at && status !== "DELIVERED" ? "animate-pulse" : ""}`} />
            ))}
          </div>
        )}
        <Link href={`/orders/${placed.id}`} className="mt-2 inline-block text-sm font-bold underline underline-offset-2">
          Track your order →
        </Link>
      </div>
    </li>
  );
}

function CartPanel({
  cart, busy, error, onQty, onPlace,
}: { cart: Cart; busy: boolean; error: string; onQty: (dishId: string, qty: number) => void; onPlace: () => void }) {
  const qtyBtn = "grid size-7 place-items-center rounded-full border-2 border-cream-light text-sm font-bold hover:bg-cream-light hover:text-cobalt disabled:opacity-50";
  return (
    <aside aria-label="Your cart" className="h-fit rounded-[var(--radius-card)] border-[3px] border-ink bg-cobalt p-5 text-cream-light shadow-[4px_4px_0_var(--color-ink)]">
      <p className="font-script text-3xl">Your cart{cart.item_count > 0 && ` (${cart.item_count})`}</p>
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
                <div className="flex items-start justify-between gap-3">
                  <span className="font-bold">{i.name}</span>
                  <span>₹{i.line_total}</span>
                </div>
                <div className="mt-1.5 flex items-center justify-between gap-2">
                  <div className="flex gap-1">
                    <span className={`rounded-full border-2 border-cream-light px-2 text-[10px] font-bold uppercase ${i.veg_type === "nonveg" ? "bg-tangerine" : "bg-grove"}`}>
                      {i.veg_type}
                    </span>
                    {i.spice_level > 0 && <span aria-label={`spice ${i.spice_level} of 5`}>{"🌶️".repeat(Math.min(i.spice_level, 5))}</span>}
                  </div>
                  <div className="flex items-center gap-2">
                    <button className={qtyBtn} disabled={busy} onClick={() => onQty(i.dish_id, i.quantity - 1)} aria-label={`One less ${i.name}`}>−</button>
                    <span className="w-4 text-center font-bold" aria-label={`quantity ${i.quantity}`}>{i.quantity}</span>
                    <button className={qtyBtn} disabled={busy || i.quantity >= 20} onClick={() => onQty(i.dish_id, i.quantity + 1)} aria-label={`One more ${i.name}`}>+</button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-4 flex justify-between border-t-2 border-cream-light/40 pt-3 text-lg font-bold">
            <span>Total</span>
            <span>₹{cart.total}</span>
          </p>
          {cart.eta_minutes != null && <p className="text-xs text-cream/80">Arrives in about {cart.eta_minutes} min</p>}
          <button
            onClick={onPlace}
            disabled={busy}
            className="mt-4 w-full rounded-full border-2 border-ink bg-mustard px-6 py-3 text-xs font-bold tracking-[0.14em] text-ink uppercase shadow-[3px_3px_0_var(--color-ink)] transition hover:-translate-y-0.5 disabled:opacity-50"
          >
            Place order →
          </button>
          <p className="mt-2 text-center text-[11px] text-cream/80">Genie shows the final total first; nothing is placed until you say yes.</p>
        </>
      )}
      {error && <p role="alert" className="mt-3 rounded-xl bg-cream-light px-3 py-2 text-xs font-bold text-[#b3261e]">{error}</p>}
    </aside>
  );
}
