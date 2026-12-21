import type { Metadata } from "next";
import Link from "next/link";

import { AuthForms } from "@/components/auth-forms";
import { CheckerBand, Mascot } from "@/components/ds";

export const metadata: Metadata = { title: "Sign in · Twiggy" };

export default function LoginPage() {
  return (
    <main className="flex min-h-dvh flex-col">
      <CheckerBand />
      <div className="mx-auto grid w-full max-w-5xl flex-1 items-center gap-10 px-6 py-12 md:grid-cols-[1fr_1.1fr]">
        <div className="hidden text-center md:block">
          <Link href="/" className="font-display text-6xl font-black text-grove uppercase">
            Twiggy
          </Link>
          <p className="font-script text-2xl text-grove">Food, ordered by Genie</p>
          <Mascot name="chai" priority className="wobble mx-auto mt-8 h-auto w-64" />
        </div>
        <AuthForms />
      </div>
      <CheckerBand />
    </main>
  );
}
