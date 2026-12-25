import type { Metadata } from "next";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { Chat, type Meal, type Pick, type Usual } from "@/components/chat";
import { Mascot } from "@/components/ds";
import { type Cart, type User, backend, sessionToken } from "@/lib/backend";
import { CONV_COOKIE, type Saved, replay } from "@/lib/chat-events";
import { DEFAULT_TZ, TZ_COOKIE } from "@/lib/time-zone";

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

type Dish = Omit<Pick, "dish_id"> & { id: string };
type Suggestions = { meal: Meal; dishes: Dish[] };

async function ChatLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  // The open chat is drawn here, on the server, so a reload shows it at once (no late swap).
  const jar = await cookies();
  const convId = jar.get(CONV_COOKIE)?.value;
  const timeZone = encodeURIComponent((jar.get(TZ_COOKIE)?.value ?? DEFAULT_TZ).slice(0, 64));
  const valid = convId && /^[0-9a-f-]{36}$/.test(convId) ? convId : null; // it goes into a URL path
  const [me, cart, suggested, usualRes, saved] = await Promise.all([
    backend("/api/me", { token }),
    backend("/api/cart", { token }),
    backend(`/api/suggestions?time_zone=${timeZone}`, { token }), // for this hour, already filtered by the profile
    backend("/api/orders/usual", { token }), // 404 until the first order
    valid ? backend(`/api/chat/${valid}`, { token }) : null,
  ]);
  if (me.status === 401) redirect("/signout");
  if (!me.ok || !cart.ok) throw new Error(`backend unavailable (${me.status}/${cart.status})`);
  const now: Suggestions | null = suggested.ok ? await suggested.json() : null;
  const picks: Pick[] = (now?.dishes ?? []).map((d) => ({ ...d, dish_id: d.id }));
  const usual: Usual | null = usualRes.ok ? await usualRes.json() : null;
  const user = (await me.json()) as User;
  const entries = saved?.ok ? replay((await saved.json()) as Saved) : [];
  return (
    <AppShell user={user}>
      <Chat
        user={user}
        initialCart={(await cart.json()) as Cart}
        picks={picks}
        meal={now?.meal ?? null}
        usual={usual?.can_reorder ? usual : null}
        initialEntries={entries}
        initialConversation={entries.length ? valid : null}
      />
    </AppShell>
  );
}
