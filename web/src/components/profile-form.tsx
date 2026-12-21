"use client";

import Link from "next/link";
import { useActionState } from "react";

import { type FormState, updateProfile } from "@/app/actions";
import { ALLERGENS, CITIES, DIETS, Field, input, label } from "@/components/auth-forms";
import { Pill } from "@/components/ds";
import type { User } from "@/lib/backend";

export function ProfileForm({ user }: { user: User }) {
  const [state, action, saving] = useActionState<FormState, FormData>(updateProfile, {});
  const vals = state.values;
  const v = (k: keyof User & string) => (typeof vals?.[k] === "string" ? (vals[k] as string) : String(user[k] ?? ""));
  const allergens = (vals?.allergens as string[] | undefined) ?? user.allergens;
  // Remount after each save so React's form reset shows the echoed values.
  const key = JSON.stringify(vals ?? null);

  return (
    <form key={key} action={action} className="space-y-4">
      <p className="text-sm">
        Signed in as <b>{user.email ?? "guest"}</b>
      </p>
      <Field name="name" text="Name" autoComplete="name" maxLength={100} defaultValue={v("name")} />
      <div className="grid gap-4 sm:grid-cols-3">
        <label className={label}>
          City
          <select name="city" className={input} defaultValue={v("city")}>
            {CITIES.map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label className={label}>
          Diet
          <select name="diet" className={input} defaultValue={v("diet")}>
            {DIETS.map(([d, t]) => <option key={d} value={d}>{t}</option>)}
          </select>
        </label>
        <Field name="budget" text="Budget (₹)" type="number" min={0} max={100000} defaultValue={v("budget")} />
      </div>
      <fieldset>
        <legend className={label}>Allergies</legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {ALLERGENS.map(([a, t]) => (
            <label key={a} className="cursor-pointer">
              <input type="checkbox" name="allergens" value={a} defaultChecked={allergens.includes(a)} className="peer sr-only" />
              <span className="inline-block rounded-full border-2 border-ink px-3 py-1 text-xs font-bold peer-checked:bg-tangerine peer-focus-visible:outline-3 peer-focus-visible:outline-mustard">
                {t}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <Field name="address" text="Delivery address" autoComplete="street-address" maxLength={300} defaultValue={v("address")} />
      {state.error && <p role="alert" className="text-sm font-bold text-[#b3261e]">{state.error}</p>}
      {state.saved && <p role="status" className="text-sm font-bold text-grove">Saved. Orders are checked against it right away; start a new chat so Genie talks with the new details too.</p>}
      <div className="flex gap-3">
        <Pill variant="grove" disabled={saving} className="flex-1">
          {saving ? "Saving…" : "Save"}
        </Pill>
        <Link href="/chat" className="rounded-full border-2 border-ink px-5 py-2 text-xs font-bold tracking-widest uppercase">
          Back to chat
        </Link>
      </div>
    </form>
  );
}
