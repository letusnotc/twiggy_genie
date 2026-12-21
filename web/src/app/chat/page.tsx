import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { Chat, type Pick } from "@/components/chat";
import { Mascot } from "@/components/ds";
import { type Cart, type User, backend, sessionToken } from "@/lib/backend";

export const metadata: Metadata = { title: "Chat · Twiggy" };

export default function ChatPage() {
  return (
    <Suspense
      fallback={
        <div className="grid min-h-dvh place-items-center">
          <Mascot name="chai" className="wobble h-auto w-32" />
        </div>
      }
    >
      <ChatLoader />
    </Suspense>
  );
}

type Dish = Omit<Pick, "dish_id" | "restaurant_name"> & { id: string };
type SearchOut = { results: { restaurant: { name: string }; matching_dishes: Dish[] }[] };

async function ChatLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const [me, cart, search] = await Promise.all([
    backend("/api/me", { token }),
    backend("/api/cart", { token }),
    backend("/api/restaurants?limit=6", { token }), // already filtered by the profile's diet, allergies and city
  ]);
  if (me.status === 401) redirect("/signout");
  if (!me.ok || !cart.ok) throw new Error(`backend unavailable (${me.status}/${cart.status})`);
  const found: SearchOut = search.ok ? await search.json() : { results: [] };
  const picks: Pick[] = found.results
    .flatMap(({ restaurant, matching_dishes: [d] }) => (d ? [{ ...d, dish_id: d.id, restaurant_name: restaurant.name }] : []))
    .filter((p, i, all) => all.findIndex((q) => q.name === p.name) === i) // same dish from two places: show it once
    .slice(0, 3);
  const user = (await me.json()) as User;
  return (
    <AppShell user={user}>
      <Chat user={user} initialCart={(await cart.json()) as Cart} picks={picks} />
    </AppShell>
  );
}
