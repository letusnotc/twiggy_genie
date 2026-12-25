"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { logout } from "@/app/actions";
import { Mascot } from "@/components/ds";
import type { User } from "@/lib/backend";
import { rememberChat } from "@/lib/chat-events";
import { saveTimeZone } from "@/lib/time-zone";


const NAV = [
  { href: "/chat", label: "Chat", icon: "M3 11.5 12 4l9 7.5M5 10v10h14V10" },
  { href: "/orders", label: "Orders", icon: "M6 8h12l-1 12H7L6 8Zm3 0a3 3 0 0 1 6 0" },
  { href: "/analysis", label: "Analysis", icon: "M5 20v-7M12 20V5M19 20v-11" },
  { href: "/profile", label: "Profile", icon: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9c1.5-4 4.5-6 8-6s6.5 2 8 6" },
];

function Icon({ d, className = "size-5" }: { d: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={className} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}

const DIET_LABEL = { veg: "Veg", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Non-veg" } as const;

/** Header with the user menu, plus the left navigation, around every signed-in page. */
export function AppShell({ user, children }: { user: User; children: ReactNode }) {
  const path = usePathname();
  const active = (href: string) => path === href || path.startsWith(`${href}/`);
  const router = useRouter();
  useEffect(() => {
    if (saveTimeZone()) router.refresh(); // first visit from this time zone: redraw for it
  }, [router]);
  const clearChat = () => rememberChat(null);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-20 flex items-center justify-between border-b-[3px] border-ink bg-cream px-4 py-3 md:px-8">
        <Link href="/chat" className="font-display text-3xl font-black text-grove uppercase">
          Twiggy
        </Link>
        <div className="flex items-center gap-3">
          <span className="hidden items-center gap-2 rounded-full border-2 border-grove bg-cream-light px-3 py-1.5 text-xs font-bold text-grove md:inline-flex">
            <span aria-hidden className="size-2 rounded-full bg-grove" /> Genie is on
          </span>
          <details className="relative">
            <summary className="flex cursor-pointer list-none items-center gap-2 rounded-full border-2 border-ink bg-cream-light py-1 pr-3 pl-1 text-sm font-bold focus-visible:outline-3 focus-visible:outline-mustard [&::-webkit-details-marker]:hidden">
              <span className="grid size-8 place-items-center rounded-full border-2 border-ink bg-mustard">
                <Icon d={NAV[3].icon} className="size-4" />
              </span>
              <span className="max-w-32 truncate">{user.name || "You"}</span>
              <Icon d="m6 9 6 6 6-6" className="size-4" />
            </summary>
            <div className="absolute right-0 mt-2 w-64 rounded-2xl border-[3px] border-ink bg-cream-light p-2 shadow-[4px_4px_0_var(--color-ink)]">
              <p className="px-3 py-2 text-xs text-ink/70">
                {DIET_LABEL[user.diet]} · {user.city} · budget ₹{user.budget}
                {user.allergens.length > 0 && ` · no ${user.allergens.join(", ").replace(/_/g, " ")}`}
              </p>
              {NAV.map((n) => (
                <Link key={n.href} href={n.href} className="flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-bold hover:bg-mustard">
                  <Icon d={n.icon} /> {n.label === "Profile" ? "Edit profile" : n.label}
                </Link>
              ))}
              <form action={logout} onSubmit={clearChat}>
                <button className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm font-bold hover:bg-tangerine">
                  <Icon d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10" /> Log out
                </button>
              </form>
            </div>
          </details>
        </div>
      </header>

      <div className="flex flex-1">
        <nav aria-label="Main" className="sticky top-[67px] hidden h-[calc(100dvh-67px)] w-48 shrink-0 flex-col border-r-[3px] border-ink px-3 py-6 md:flex">
          <ul className="space-y-1">
            {NAV.map((n) => (
              <li key={n.href}>
                <Link
                  href={n.href}
                  aria-current={active(n.href) ? "page" : undefined}
                  className={`flex items-center gap-3 rounded-2xl px-4 py-2.5 text-sm font-bold ${active(n.href) ? "border-2 border-ink bg-mustard shadow-[3px_3px_0_var(--color-ink)]" : "hover:bg-cream-light"}`}
                >
                  <Icon d={n.icon} /> {n.label}
                </Link>
              </li>
            ))}
          </ul>
          <div className="mt-auto text-center">
            <Mascot name="thali" className="mx-auto h-auto w-28" />
            <p className="mt-1 font-script text-xl text-grove">Food, ordered by Genie</p>
          </div>
        </nav>
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
