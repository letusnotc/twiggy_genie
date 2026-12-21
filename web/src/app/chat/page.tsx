import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { Chat } from "@/components/chat";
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

async function ChatLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const [me, cart] = await Promise.all([backend("/api/me", { token }), backend("/api/cart", { token })]);
  if (me.status === 401) redirect("/signout");
  if (!me.ok || !cart.ok) throw new Error(`backend unavailable (${me.status}/${cart.status})`);
  return <Chat user={(await me.json()) as User} initialCart={(await cart.json()) as Cart} />;
}
