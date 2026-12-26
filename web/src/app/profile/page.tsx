import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { Mascot } from "@/components/ds";
import { PrivacySection, ProfileForm } from "@/components/profile-form";
import { type User, backend, sessionToken } from "@/lib/backend";

export const metadata: Metadata = { title: "Your profile · Twiggy" };

export default function ProfilePage() {
  return (
    <Suspense fallback={<Mascot name="chai" className="wobble mx-auto mt-24 h-auto w-24" />}>
      <ProfileLoader />
    </Suspense>
  );
}

async function ProfileLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const me = await backend("/api/me", { token });
  if (me.status === 401) redirect("/signout");
  if (!me.ok) throw new Error(`backend unavailable (${me.status})`);
  const user = (await me.json()) as User;
  return (
    <AppShell user={user}>
      <div className="mx-auto w-full max-w-2xl px-4 py-8 md:px-8">
        <h1 className="font-display text-4xl font-black">Your profile</h1>
        <div className="mt-6 rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-6 shadow-[6px_6px_0_var(--color-ink)]">
          <ProfileForm user={user} />
        </div>
        <div className="mt-6 rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-6 shadow-[6px_6px_0_var(--color-ink)]">
          <PrivacySection />
        </div>
      </div>
    </AppShell>
  );
}
