/* Living reference for the Twiggy design system: tokens and primitives, rendered for real. */
import type { Metadata } from "next";

import { Blob, CheckerBand, Display, Doodle, Mascot, Pill, ScriptTitle, Underline, doodles, mascots } from "@/components/ds";

export const metadata: Metadata = { title: "Design system · Twiggy" };

const colors = [
  ["grove", "#1E7B3C", "Primary green: logo, hero, headlines", "bg-grove"],
  ["grove-dark", "#17602F", "Hover and pressed green", "bg-grove-dark"],
  ["ink", "#1B3A2A", "Outlines and body text", "bg-ink"],
  ["cream", "#F4ECD6", "Page background", "bg-cream"],
  ["cream-light", "#FAF5E8", "Text on dark panels, cards", "bg-cream-light"],
  ["cobalt", "#2350C8", "Feature panels", "bg-cobalt"],
  ["mustard", "#F5C518", "Sparkles, underline, focus ring", "bg-mustard"],
  ["tangerine", "#F08A24", "Secondary accent", "bg-tangerine"],
];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t-2 border-ink/15 py-10">
      <h2 className="mb-6 text-xs font-bold tracking-[0.2em] uppercase">{title}</h2>
      {children}
    </section>
  );
}

export default function DesignSystem() {
  return (
    <main>
      <CheckerBand />
      <div className="mx-auto max-w-5xl px-6 py-12">
        <ScriptTitle className="text-grove">Twiggy design system</ScriptTitle>
        <p className="mt-2 max-w-xl text-sm">
          Retro food-poster style: flat colours, one dark-green ink outline on everything, soft serif
          headlines, a script for section titles, and cartoon mascots. Tokens live in{" "}
          <code className="font-bold">app/globals.css</code>, primitives in{" "}
          <code className="font-bold">components/ds.tsx</code>.
        </p>

        <Section title="Colour">
          <ul className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {colors.map(([name, hex, use, bg]) => (
              <li key={name}>
                <div className={`h-20 rounded-2xl border-2 border-ink ${bg}`} />
                <p className="mt-2 text-sm font-bold">{name}</p>
                <p className="font-mono text-xs">{hex}</p>
                <p className="text-xs opacity-75">{use}</p>
              </li>
            ))}
          </ul>
        </Section>

        <Section title="Type">
          <div className="space-y-6">
            <div>
              <p className="text-xs opacity-60">Display · Fraunces, extra bold, soft</p>
              <Display className="text-grove">Done <Underline>right</Underline></Display>
            </div>
            <div>
              <p className="text-xs opacity-60">Script · Yellowtail</p>
              <ScriptTitle className="text-grove">Crowd Favorites</ScriptTitle>
            </div>
            <div>
              <p className="text-xs opacity-60">Heading · Fraunces bold</p>
              <h3 className="font-display text-xl font-bold">The Original GG Burger</h3>
            </div>
            <div>
              <p className="text-xs opacity-60">Body · DM Sans</p>
              <p className="max-w-prose text-sm">Made with a juicy 100% plant-based burger patty.</p>
            </div>
            <div>
              <p className="text-xs opacity-60">Label · DM Sans bold, tracked caps</p>
              <p className="text-xs font-bold tracking-[0.2em] uppercase">Store hours</p>
            </div>
          </div>
        </Section>

        <Section title="Components">
          <div className="flex flex-wrap items-center gap-6">
            <Pill>View our full menu</Pill>
            <Pill variant="grove">Order now</Pill>
            <Blob color="cobalt">Healthier</Blob>
            <Blob color="grove" shape={1}>Sustainable</Blob>
            <Blob color="tangerine" shape={2}>Just as Delicious</Blob>
            <Blob color="mustard">Spicy</Blob>
          </div>
          <div className="mt-8 rounded-[var(--radius-card)] border-[3px] border-ink bg-cobalt p-6 text-cream-light">
            <ScriptTitle>On a cobalt panel</ScriptTitle>
            <Pill className="mt-4">Cream pill on blue</Pill>
          </div>
          <p className="mt-6 text-xs opacity-60">Checker band</p>
          <CheckerBand className="mt-2 rounded" />
        </Section>

        <Section title="Mascots">
          <ul className="grid grid-cols-2 gap-6 sm:grid-cols-6">
            {(Object.keys(mascots) as (keyof typeof mascots)[]).map((m) => (
              <li key={m} className="text-center">
                <Mascot name={m} className="mx-auto h-36 w-auto" />
                <p className="mt-2 font-mono text-xs">{m}</p>
              </li>
            ))}
          </ul>
        </Section>

        <Section title="Doodles">
          <ul className="flex flex-wrap items-end gap-8">
            {(Object.keys(doodles) as (keyof typeof doodles)[]).map((d) => (
              <li key={d} className="text-center">
                <Doodle name={d} className="mx-auto h-14 w-auto" />
                <p className="mt-2 font-mono text-xs">{d}</p>
              </li>
            ))}
          </ul>
        </Section>
      </div>
      <CheckerBand />
    </main>
  );
}
