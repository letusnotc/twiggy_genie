/* Twiggy design-system primitives. Tokens live in app/globals.css (@theme). */
import Image, { type StaticImageData } from "next/image";
import type { ComponentProps, ReactNode } from "react";

import celebrate from "../../public/art/mascot-celebrate.webp";
import chai from "../../public/art/mascot-chai.webp";
import dosa from "../../public/art/mascot-dosa.webp";
import rider from "../../public/art/mascot-rider.webp";
import samosa from "../../public/art/mascot-samosa.webp";
import stepSafe from "../../public/art/step-safe.webp";
import stepSay from "../../public/art/step-say.webp";
import stepYes from "../../public/art/step-yes.webp";
import thali from "../../public/art/mascot-thali.webp";
import chilliGreen from "../../public/art/doodle-chilli-green.webp";
import chilliRed from "../../public/art/doodle-chilli-red.webp";
import heart from "../../public/art/doodle-heart.webp";
import leaf from "../../public/art/doodle-leaf.webp";
import sparkle from "../../public/art/doodle-sparkle.webp";
import squiggleBlue from "../../public/art/doodle-squiggle-blue.webp";
import squiggleOrange from "../../public/art/doodle-squiggle-orange.webp";
import star from "../../public/art/doodle-star.webp";
import steam from "../../public/art/doodle-steam.webp";

export const mascots = { dosa, samosa, chai, rider, thali, celebrate, stepSay, stepSafe, stepYes } satisfies Record<string, StaticImageData>;
export const doodles = {
  sparkle, star, heart, leaf, steam, chilliRed, chilliGreen, squiggleBlue, squiggleOrange,
} satisfies Record<string, StaticImageData>; // prettier-ignore

const cx = (...c: (string | false | undefined)[]) => c.filter(Boolean).join(" ");

/** A character illustration. Decorative unless given alt text. */
export function Mascot({
  name, className, alt = "", priority,
}: { name: keyof typeof mascots; className?: string; alt?: string; priority?: boolean }) {
  return (
    <Image src={mascots[name]} alt={alt} aria-hidden={!alt} priority={priority} className={className} />
  );
} // prettier-ignore

/** A small sticker (sparkle, chilli, leaf...), always decorative. */
export function Doodle({ name, className }: { name: keyof typeof doodles; className?: string }) {
  return <Image src={doodles[name]} alt="" aria-hidden className={cx("pointer-events-none select-none", className)} />;
}

/** Green/cream checkerboard trim used at the edges of sections. */
export function CheckerBand({ className }: { className?: string }) {
  return <div aria-hidden className={cx("checker", className)} />;
}

/** Hand-drawn underline under a word, e.g. "done <Underline>right</Underline>". */
export function Underline({ children, color = "mustard" }: { children: ReactNode; color?: "mustard" | "tangerine" }) {
  return (
    <span className="relative inline-block">
      {children}
      <svg aria-hidden viewBox="0 0 200 20" preserveAspectRatio="none" className="absolute -bottom-[0.18em] left-0 h-[0.28em] w-full">
        <path d="M4 14 C 50 4, 120 2, 196 9" fill="none" strokeWidth="9" strokeLinecap="round"
          className={color === "mustard" ? "stroke-mustard" : "stroke-tangerine"} />
      </svg>
    </span>
  ); // prettier-ignore
}

/** Script-font section title, e.g. "The Green Grillers Co. Recipe". */
export function ScriptTitle({ className, ...p }: ComponentProps<"h2">) {
  return <h2 className={cx("font-script text-3xl md:text-5xl", className)} {...p} />;
}

/** Big soft-serif headline. */
export function Display({ className, ...p }: ComponentProps<"h1">) {
  return <h1 className={cx("font-display text-5xl leading-[0.95] font-extrabold md:text-7xl", className)} {...p} />;
}

const blobShapes = [
  "60% 40% 55% 45% / 55% 45% 55% 45%",
  "45% 55% 40% 60% / 60% 40% 60% 40%",
  "55% 45% 60% 40% / 45% 60% 40% 55%",
];
const blobColors = {
  cobalt: "bg-cobalt text-cream-light",
  grove: "bg-grove text-cream-light",
  tangerine: "bg-tangerine text-ink",
  mustard: "bg-mustard text-ink",
} as const;

/** Irregular blob sticker label, e.g. "Healthier". */
export function Blob({
  children, color = "cobalt", shape = 0, className,
}: { children: ReactNode; color?: keyof typeof blobColors; shape?: 0 | 1 | 2; className?: string }) {
  return (
    <span style={{ borderRadius: blobShapes[shape] }}
      className={cx("inline-flex items-center justify-center border-[3px] border-ink px-5 py-3 font-display text-sm font-bold italic shadow-[3px_3px_0_var(--color-ink)]", blobColors[color], className)}>
      {children}
    </span>
  ); // prettier-ignore
}

/** Rounded pill button, e.g. "VIEW OUR FULL MENU". */
export const pillClass = (variant: "cream" | "grove" = "cream", className?: string) =>
  cx(
    "inline-block rounded-full border-2 border-ink px-6 py-2.5 text-center text-xs font-bold tracking-[0.14em] uppercase shadow-[3px_3px_0_var(--color-ink)] transition hover:-translate-y-0.5 active:translate-y-0 active:shadow-none focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-mustard disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-y-0",
    variant === "cream" ? "bg-cream-light text-ink" : "bg-grove text-cream-light",
    className,
  );

export function Pill({ className, variant = "cream", ...p }: ComponentProps<"button"> & { variant?: "cream" | "grove" }) {
  return <button className={pillClass(variant, className)} {...p} />;
}

/** Rounded frame for photos (or illustrations until real photos exist). */
export function PhotoFrame({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className={cx("relative overflow-hidden rounded-[var(--radius-card)] border-[3px] border-ink", className)}>
      {children}
    </div>
  );
}
