import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { Analysis } from "@/components/analysis";
import { AppShell } from "@/components/app-shell";
import { Mascot } from "@/components/ds";
import { type User, backend, sessionToken } from "@/lib/backend";

export const metadata: Metadata = { title: "Your food analysis · Twiggy" };

export default function AnalysisPage() {
  return (
    <Suspense fallback={<Mascot name="thali" className="wobble mx-auto mt-24 h-auto w-40" />}>
      <AnalysisLoader />
    </Suspense>
  );
}

async function AnalysisLoader() {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const me = await backend("/api/me", { token });
  if (me.status === 401) redirect("/signout");
  if (!me.ok) throw new Error(`backend unavailable (${me.status})`);
  return (
    <AppShell user={(await me.json()) as User}>
      <Analysis />
    </AppShell>
  );
}
