import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { Mascot } from "@/components/ds";
import { ProfileForm } from "@/components/profile-form";
import { type User, backend, sessionToken } from "@/lib/backend";

export const metadata: Metadata = { title: "Your profile · Twiggy" };

export default function ProfilePage() {
  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-8 md:px-8">
      <Link href="/chat" className="font-display text-3xl font-black text-grove uppercase">
        Twiggy
      </Link>
      <h1 className="mt-6 font-display text-4xl font-black text-ink">Your profile</h1>
      <div className="mt-6 rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-6 shadow-[6px_6px_0_var(--color-ink)]">
        <Suspense fallback={<Mascot name="chai" className="wobble mx-auto h-auto w-24" />}>
          <ProfileLoader />
        </Suspense>
      </div>
    </main>
  );
}

async function ProfileLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const me = await backend("/api/me", { token });
  if (me.status === 401) redirect("/signout");
  if (!me.ok) throw new Error(`backend unavailable (${me.status})`);
  return <ProfileForm user={(await me.json()) as User} />;
}
