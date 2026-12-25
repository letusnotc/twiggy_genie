"use client";

import Link from "next/link";
import { type ReactNode, useRef, useState } from "react";

import { Mascot, Pill, type mascots } from "@/components/ds";
import { browserTimeZone } from "@/lib/time-zone";

type Count = { name: string; count: number };
type Insights = {
  orders: number;
  spent: number;
  average: number;
  first_order: string;
  restaurants: Count[];
  cuisines: Count[];
  dishes: Count[];
  meals: Count[];
  weekday: string;
  average_spice: number;
  veg_percent: number;
  budget: number;
  over_budget: number;
  nutrition: { calories: number; protein_g: number; calories_per_plate: number; protein_g_per_plate: number; most_protein: string } | null;
};
type Story = {
  personality: string;
  about: string;
  pattern: string;
  tip: string;
  try_next: { why: string; dish: { id: string; name: string; restaurant_name: string; price: number } } | null;
};

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;
const MEAL: Record<string, string> = { breakfast: "breakfast", lunch: "lunch", snacks: "tea time", dinner: "dinner", "late-night": "late at night" };
const spiceMood = (s: number) => (s >= 3.5 ? "You like it hot." : s >= 2 ? "A happy medium." : "Easy on the chillies.");

export function Analysis() {
  const [stats, setStats] = useState<Insights | "none" | null>(null);
  const [story, setStory] = useState<Story | "failed" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // The numbers come from the database at once; Genie's cards join the deck when they're written.
  async function analyse() {
    setBusy(true);
    setError("");
    const query = `?time_zone=${encodeURIComponent(browserTimeZone())}`;
    try {
      const res = await fetch(`/api/insights${query}`);
      if (res.status === 404) return setStats("none");
      if (!res.ok) throw new Error();
      setStats(await res.json());
    } catch {
      return setError("Couldn't read your orders. Please try again.");
    } finally {
      setBusy(false);
    }
    await writeStory();
  }

  async function writeStory() {
    setStory(null);
    const query = `?time_zone=${encodeURIComponent(browserTimeZone())}`;
    const res = await fetch(`/api/insights/story${query}`, { method: "POST" }).catch(() => null);
    setStory(res?.ok ? await res.json() : "failed");
  }

  if (stats && stats !== "none") return <Deck>{cards(stats, story, writeStory)}</Deck>;
  return (
    <div className="mx-auto max-w-xl px-4 py-12 text-center">
      <Mascot name={stats === "none" ? "rider" : "thali"} priority className="wobble mx-auto h-auto w-44" />
      <h1 className="mt-6 font-display text-4xl font-black text-grove">{stats === "none" ? "Nothing to analyse yet" : "What does your food say about you?"}</h1>
      <p className="mt-3">
        {stats === "none"
          ? "Order something first, then come back for your story."
          : "Your favourites, your habits and your spending, plus Genie's take on it all."}
      </p>
      {stats === "none" ? (
        <Link href="/chat" className="mt-6 inline-block font-bold text-grove underline underline-offset-2">Ask Genie for something →</Link>
      ) : (
        <Pill variant="grove" className="mt-6" disabled={busy} onClick={analyse}>{busy ? "Reading your orders…" : "Analyse my orders"}</Pill>
      )}
      {error && <p role="alert" className="mt-4 text-sm font-bold text-[#b3261e]">{error}</p>}
    </div>
  );
}

function cards(s: Insights, story: Story | "failed" | null, retry: () => void): ReactNode[] {
  const [dish, ...moreDishes] = s.dishes;
  const [place, ...morePlaces] = s.restaurants;
  const [meal] = s.meals;
  const since = new Date(s.first_order).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const list = [
    <Card key="total" tone="grove" mascot="celebrate" kicker="So far" big={plural(s.orders, "order")}>
      {rupees(s.spent)} in total, about {rupees(s.average)} each. First order: {since}.
    </Card>,
    <Card key="dish" tone="mustard" mascot="dosa" kicker="Your number one" big={dish.name}>
      {plural(dish.count, "plate")} so far.
      {moreDishes.length > 0 && ` Next: ${moreDishes.map((d) => `${d.name} (${d.count})`).join(", ")}.`}
    </Card>,
    <Card key="place" tone="cobalt" mascot="rider" kicker="Favourite place" big={place.name}>
      {plural(place.count, "order")} from here.
      {morePlaces.length > 0 && ` Also: ${morePlaces.map((r) => r.name).join(", ")}.`} Top cuisine: {s.cuisines[0].name}.
    </Card>,
    <Card key="time" tone="tangerine" mascot="chai" kicker="You order most" big={`${MEAL[meal.name] ?? meal.name}`.replace(/^./, (c) => c.toUpperCase())}>
      Your busiest day is {s.weekday}.{" "}
      {s.meals.map((m) => `${(MEAL[m.name] ?? m.name).replace(/^./, (c) => c.toUpperCase())}: ${m.count}`).join(" · ")}
    </Card>,
    <Card key="taste" tone="cream" mascot="samosa" kicker="Spice level" big={`${s.average_spice} out of 5`}>
      {spiceMood(s.average_spice)} {s.veg_percent}% of your plates were veg.
    </Card>,
    s.nutrition && (
      <Card key="fuel" tone="mustard" mascot="stepSafe" kicker="Fuel check" big={`~${s.nutrition.calories_per_plate} kcal, ${s.nutrition.protein_g_per_plate} g protein`} ai="Estimates generated by an LLM">
        That&apos;s an average plate. So far: about {s.nutrition.calories.toLocaleString("en-IN")} kcal and {s.nutrition.protein_g.toLocaleString("en-IN")} g of protein.
        Your most protein-packed dish: {s.nutrition.most_protein}.
      </Card>
    ),
    <Card key="budget" tone="grove" mascot="thali" kicker="Budget check" big={s.over_budget ? `${s.over_budget} of ${s.orders} over` : "Always within budget"}>
      Your budget is {rupees(s.budget)} an order; you spend about {rupees(s.average)}.
    </Card>,
  ].filter(Boolean);
  if (story === null)
    return [...list, <Card key="genie" tone="mustard" mascot="chai" kicker="Genie's take" big="Genie is reading your orders…" />];
  if (story === "failed")
    return [
      ...list,
      <Card key="genie" tone="mustard" mascot="chai" kicker="Genie's take" big="Genie is out of words">
        <span className="block">Your numbers are all here, but the story didn&apos;t come through.</span>
        <Pill className="mt-4" onClick={retry}>Try again</Pill>
      </Card>,
    ];
  return [
    ...list,
    <Card key="genie" tone="mustard" mascot="celebrate" kicker="Genie calls you" big={story.personality} ai="Written by an LLM from your orders">{story.about}</Card>,
    <Card key="pattern" tone="cobalt" mascot="chai" kicker="Genie noticed" ai="Written by an LLM from your orders">
      <span className="block">{story.pattern}</span>
      <span className="mt-4 block"><b>Tip:</b> {story.tip}</span>
    </Card>,
    ...(story.try_next ? [<TryNext key="try" {...story.try_next} />] : []),
  ];
}

const TONE = {
  grove: "bg-grove text-cream-light",
  cobalt: "bg-cobalt text-cream-light",
  mustard: "bg-mustard",
  tangerine: "bg-tangerine",
  cream: "bg-cream-light",
};

function Card({
  tone, mascot, kicker, big, ai, children,
}: { tone: keyof typeof TONE; mascot: keyof typeof mascots; kicker: string; big?: string; ai?: string; children?: ReactNode }) {
  return (
    <div className={`flex h-full flex-col rounded-[var(--radius-card)] border-[3px] border-ink p-7 shadow-[5px_5px_0_var(--color-ink)] ${TONE[tone]}`}>
      <p className="font-script text-3xl">{kicker}</p>
      {big && <p className="mt-2 font-display text-4xl leading-tight font-black break-words">{big}</p>}
      <div className="mt-4 text-base leading-relaxed">{children}</div>
      <div className="mt-auto flex items-end justify-between pt-6">
        <span className="text-xs">{ai && `✦ ${ai}`}</span>
        <Mascot name={mascot} className="h-32 w-auto" />
      </div>
    </div>
  );
}

function TryNext({ dish, why }: NonNullable<Story["try_next"]>) {
  const [state, setState] = useState<"idle" | "adding" | "added" | string>("idle");
  async function add() {
    setState("adding");
    const res = await fetch("/api/cart/items", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ dish_id: dish.id, quantity: 1 }),
    }).catch(() => null);
    const body = await res?.json().catch(() => null);
    if (res?.ok) setState("added");
    else setState(body?.error === "cart_has_other_restaurant" ? "Your cart has dishes from another restaurant. Empty it first." : (body?.detail ?? "Couldn't add it. Please try again."));
  }
  return (
    <Card tone="tangerine" mascot="stepYes" kicker="Try this next" big={dish.name} ai="Written by an LLM from your orders">
      <span className="block text-sm font-bold">{dish.restaurant_name} · {rupees(dish.price)}</span>
      <span className="mt-2 block">{why}</span>
      <span role="status" className="mt-4 block">
        {state === "added" ? (
          <Link href="/chat" className="font-bold underline underline-offset-2">In your cart. Go to chat →</Link>
        ) : (
          <>
            <Pill disabled={state === "adding"} onClick={add}>Add to cart</Pill>
            {state !== "idle" && state !== "adding" && <span className="mt-2 block text-sm font-bold">{state}</span>}
          </>
        )}
      </span>
    </Card>
  );
}

/** One card at a time: swipe (native scroll snapping), arrow keys or the buttons. */
function Deck({ children }: { children: ReactNode[] }) {
  const track = useRef<HTMLUListElement>(null);
  const [at, setAt] = useState(0);
  const target = useRef<number | null>(null); // the card a button is sliding to
  const settle = useRef<ReturnType<typeof setTimeout>>(undefined);
  function go(i: number) {
    if (i < 0 || i >= children.length) return;
    target.current = i;
    setAt(i); // at once, so quick taps count while the last card is still sliding
    track.current?.scrollTo({ left: i * track.current.clientWidth, behavior: "smooth" });
  }
  function onScroll() {
    clearTimeout(settle.current);
    settle.current = setTimeout(() => {
      if (!track.current) return;
      const here = Math.round(track.current.scrollLeft / track.current.clientWidth);
      if (target.current === null) setAt(here); // a swipe: count the card it stopped on
      else if (target.current === here) target.current = null;
    }, 120);
  }
  const takeOver = () => void (target.current = null); // the user's own swipe beats a button's slide

  return (
    <section aria-label="Your food analysis" className="mx-auto max-w-md px-4 py-8">
      <h1 className="sr-only">Your food analysis</h1>
      <ul
        ref={track}
        tabIndex={0}
        onScroll={onScroll}
        onPointerDown={takeOver}
        onWheel={takeOver}
        onKeyDown={(e) => {
          if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
          e.preventDefault();
          go(at + (e.key === "ArrowRight" ? 1 : -1));
        }}
        className="flex snap-x snap-mandatory overflow-x-auto rounded-[var(--radius-card)] [scrollbar-width:none] focus-visible:outline-3 focus-visible:outline-mustard"
      >
        {children.map((c, i) => (
          // inert: buttons on hidden cards can't be reached with Tab
          <li key={i} inert={i !== at} className="min-h-[440px] w-full shrink-0 snap-center snap-always p-2">{c}</li>
        ))}
      </ul>
      <div className="mt-5 flex items-center justify-between">
        <Pill disabled={at === 0} onClick={() => go(at - 1)}>← Back</Pill>
        <p aria-live="polite" className="text-sm font-bold">{at + 1} of {children.length}</p>
        <Pill variant="grove" disabled={at >= children.length - 1} onClick={() => go(at + 1)}>Next →</Pill>
      </div>
    </section>
  );
}
