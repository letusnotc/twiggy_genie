/* Landing page: a 1:1 recreation of the Canva "Green and Cream Retro Nostalgia Food Website"
   layout. Copy is still the template's; Twiggy content replaces it next. Food photos are
   illustrated placeholders until real photos are chosen. */
import { Blob, CheckerBand, Display, Doodle, Mascot, PhotoFrame, Pill, ScriptTitle, Underline } from "@/components/ds";

const favorites = [
  ["The Original GG Burger", "Made with a juicy 100% plant-based burger patty"],
  ["Classic Veggie Pizza", "Our plant-based take on the fast food staple"],
  ["The Green Grillers Special", "Served with our secret house sauce"],
  ["Caesar Salad", "Greens served with plant-based chicken strips"],
  ["Plant-Based Mac & Cheese", "A guilt-free alternative to the classic comfort food"],
  ["Homemade Vegan Ice Cream", "Cap things off with a cold treat"],
];

const recipe = [
  { label: "Healthier", color: "cobalt", doodle: "leaf", bg: "bg-[#cfe6b8]" },
  { label: "Sustainable", color: "grove", doodle: "chilliRed", bg: "bg-[#f6d9a8]" },
  { label: "Just as Delicious", color: "tangerine", doodle: "steam", bg: "bg-[#f3c77e]" },
] as const;

export default function Home() {
  return (
    <main className="overflow-x-clip">
      {/* Masthead */}
      <header className="relative bg-cream pt-12 md:pt-16">
        <div className="mx-auto max-w-6xl px-6 text-center">
          <p className="font-display text-5xl font-black tracking-tight text-grove uppercase md:text-7xl">
            Green Grillers Co.
          </p>
          <p className="mt-1 font-script text-2xl text-grove md:text-3xl">Mukherjee Drive, Salt Late</p>
        </div>
        <div className="mx-auto mt-10 flex max-w-7xl items-end justify-between px-4 pb-2 md:mt-14">
          <Mascot name="dosa" priority className="wobble h-auto w-24 sm:w-36 md:w-56 lg:w-80" />
          <Doodle name="sparkle" className="mb-28 hidden w-10 lg:block" />
          <Mascot name="chai" priority className="wobble h-auto w-24 [animation-delay:-1.7s] sm:w-36 md:w-56 lg:w-80" />
          <Doodle name="star" className="mb-40 hidden w-9 lg:block" />
          <Mascot name="samosa" priority className="wobble h-auto w-28 [animation-delay:-0.9s] sm:w-40 md:w-64 lg:w-96" />
        </div>
        <CheckerBand />
      </header>

      {/* Hero */}
      <section className="bg-grove text-cream-light">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-6 py-16 md:grid-cols-[1.2fr_1fr] md:py-24">
          <div>
            <Display>
              Sustainable fast food done <Underline>right</Underline>
            </Display>
            <p className="mt-8 max-w-md text-sm leading-relaxed text-cream/90">
              What&apos;s special about your product, service, or company? Use this space to highlight the
              things that set you apart from your competition, whether it&apos;s a special feature, a
              unique philosophy, or awards and recognition that you have received. Think of this as
              your elevator pitch to get the reader&apos;s attention.
            </p>
            <Doodle name="squiggleOrange" className="mt-6 w-16" />
          </div>
          <PhotoFrame className="aspect-[4/3] bg-gradient-to-b from-[#9cc9ef] to-[#d9ecfa]">
            <Mascot name="celebrate" className="absolute inset-x-0 bottom-0 mx-auto h-[92%] w-auto" />
          </PhotoFrame>
        </div>
      </section>

      {/* Recipe */}
      <section className="relative bg-cream py-16">
        <Doodle name="sparkle" className="absolute top-10 left-[12%] w-7" />
        <Doodle name="star" className="absolute top-14 right-[14%] w-6" />
        <ScriptTitle className="text-center text-grove">The Green Grillers Co. Recipe</ScriptTitle>
        <ul className="mx-auto mt-10 grid max-w-6xl gap-8 px-6 sm:grid-cols-3">
          {recipe.map((r, i) => (
            <li key={r.label} className="relative">
              <PhotoFrame className={`grid aspect-square place-items-center ${r.bg}`}>
                <Doodle name={r.doodle} className="w-1/2" />
              </PhotoFrame>
              <Blob color={r.color} shape={i as 0 | 1 | 2} className="absolute -bottom-5 left-1/2 -translate-x-1/2 -rotate-6">
                {r.label}
              </Blob>
            </li>
          ))}
        </ul>
      </section>

      {/* Crowd favorites */}
      <section className="bg-cobalt py-16 text-cream-light">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-6 md:grid-cols-[1fr_2fr]">
          <Mascot name="thali" className="wobble mx-auto h-auto w-48 md:w-64" />
          <div>
            <ScriptTitle className="text-center md:text-left">Green Grillers Co. Crowd Favorites</ScriptTitle>
            <ul className="mt-8 grid gap-x-10 gap-y-6 sm:grid-cols-2">
              {favorites.map(([name, desc]) => (
                <li key={name}>
                  <h3 className="font-display text-lg font-bold">{name}</h3>
                  <p className="text-sm text-cream/85">{desc}</p>
                </li>
              ))}
            </ul>
            <Pill className="mt-10 w-full sm:w-auto">View our full menu</Pill>
          </div>
        </div>
      </section>

      {/* Call to action + footer */}
      <footer className="relative bg-cream">
        <div className="mx-auto grid max-w-6xl items-center gap-8 px-6 pt-16 md:grid-cols-[2fr_1fr]">
          <p className="font-display text-5xl leading-[0.95] font-extrabold text-grove md:text-7xl">
            Grab a bite at the best <Underline color="tangerine">grillery</Underline> in town!
          </p>
          <Mascot name="rider" className="mx-auto h-auto w-56 md:w-72" />
        </div>
        <div className="mx-auto grid max-w-6xl gap-6 px-6 py-10 text-xs sm:grid-cols-3">
          <div>
            <p className="font-bold tracking-widest uppercase">Store hours</p>
            <p>Mon - Fri - 10 AM to 8 PM</p>
            <p>Sat - Sun - 12 PM to 10 PM</p>
          </div>
          <div>
            <p>+91-123-456-7890</p>
            <p>hello@reallygreatsite.com</p>
          </div>
          <div>
            <p className="font-bold tracking-widest uppercase">Follow us</p>
            <div className="mt-2 flex gap-2" aria-label="Social links">
              {["f", "ig", "x"].map((s) => (
                <span key={s} className="grid size-7 place-items-center rounded-full bg-grove text-[10px] font-bold text-cream-light">
                  {s}
                </span>
              ))}
            </div>
          </div>
        </div>
        <CheckerBand />
      </footer>
    </main>
  );
}
