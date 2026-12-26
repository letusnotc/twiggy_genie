"use client";

import { useActionState, useState } from "react";

import { type FormState, login, signup } from "@/app/actions";
import { Pill } from "@/components/ds";

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
export const DIETS = [
  ["veg", "Vegetarian"],
  ["jain", "Jain"],
  ["eggetarian", "Eggetarian"],
  ["nonveg", "Non-veg"],
];
export const ALLERGENS = [
  ["dairy", "Dairy"],
  ["gluten", "Gluten"],
  ["soy", "Soy"],
  ["peanut", "Peanut"],
  ["tree_nut", "Tree nuts"],
  ["egg", "Egg"],
  ["shellfish", "Shellfish"],
];

export const input =
  "mt-1 w-full rounded-xl border-2 border-ink bg-cream-light px-3 py-2 text-sm focus-visible:outline-3 focus-visible:outline-offset-1 focus-visible:outline-mustard";
export const label = "block text-xs font-bold tracking-widest uppercase";

export function Field({ name, text, ...p }: { name: string; text: string } & React.ComponentProps<"input">) {
  return (
    <label className={label}>
      {text}
      <input name={name} className={input} {...p} />
    </label>
  );
}

export function PrivacyNote() {
  return (
    <p className="text-xs">
      Genie runs on Google Gemini. It gets your messages, orders, diet, allergies, city and budget, but not your name,
      email or address unless you type them in the chat.
    </p>
  );
}

export function AuthForms() {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [loginState, loginAction, loggingIn] = useActionState<FormState, FormData>(login, {});
  const [signupState, signupAction, signingUp] = useActionState<FormState, FormData>(signup, {});
  const error = mode === "login" ? loginState.error : signupState.error;
  const lv = loginState.values ?? {};
  const sv = signupState.values ?? {};
  const v = (vals: typeof sv, k: string, d = "") => (typeof vals[k] === "string" ? (vals[k] as string) : d);

  return (
    <div className="rounded-[var(--radius-card)] border-[3px] border-ink bg-cream-light p-6 shadow-[6px_6px_0_var(--color-ink)] md:p-8">
      <div role="tablist" className="mb-6 flex gap-2">
        {(["login", "signup"] as const).map((m) => (
          <button
            key={m}
            role="tab"
            aria-selected={mode === m}
            onClick={() => setMode(m)}
            className={`rounded-full border-2 border-ink px-4 py-1.5 text-xs font-bold tracking-widest uppercase ${mode === m ? "bg-grove text-cream-light" : "bg-transparent"}`}
          >
            {m === "login" ? "Log in" : "Sign up"}
          </button>
        ))}
      </div>

      {mode === "login" ? (
        <form action={loginAction} className="space-y-4">
          <Field name="email" text="Email" type="email" autoComplete="email" defaultValue={v(lv, "email")} required />
          <Field name="password" text="Password" type="password" autoComplete="current-password" required />
          {error && <p role="alert" className="text-sm font-bold text-[#b3261e]">{error}</p>}
          <Pill variant="grove" disabled={loggingIn} className="w-full">
            {loggingIn ? "Signing in…" : "Log in"}
          </Pill>
        </form>
      ) : (
        <form action={signupAction} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field name="name" text="Name" autoComplete="name" maxLength={100} defaultValue={v(sv, "name")} />
            <Field name="email" text="Email" type="email" autoComplete="email" defaultValue={v(sv, "email")} required />
          </div>
          <Field name="password" text="Password (8+ characters)" type="password" autoComplete="new-password" minLength={8} maxLength={128} required />
          <div className="grid gap-4 sm:grid-cols-3">
            <label className={label}>
              City
              <select key={v(sv, "city")} name="city" className={input} defaultValue={v(sv, "city", "Bengaluru")}>
                {CITIES.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            <label className={label}>
              Diet
              <select key={v(sv, "diet")} name="diet" className={input} defaultValue={v(sv, "diet", "veg")}>
                {DIETS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
              </select>
            </label>
            <Field name="budget" text="Budget (₹)" type="number" min={0} max={100000} defaultValue={v(sv, "budget", "500")} />
          </div>
          <fieldset>
            <legend className={label}>Allergies</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {ALLERGENS.map(([a, t]) => (
                <label key={a} className="cursor-pointer">
                  <input type="checkbox" name="allergens" value={a} defaultChecked={(sv.allergens as string[] | undefined)?.includes(a)} className="peer sr-only" />
                  <span className="inline-block rounded-full border-2 border-ink px-3 py-1 text-xs font-bold peer-checked:bg-tangerine peer-focus-visible:outline-3 peer-focus-visible:outline-mustard">
                    {t}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <Field name="address" text="Delivery address" autoComplete="street-address" maxLength={300} defaultValue={v(sv, "address")} />
          {error && <p role="alert" className="text-sm font-bold text-[#b3261e]">{error}</p>}
          <PrivacyNote />
          <Pill variant="grove" disabled={signingUp} className="w-full">
            {signingUp ? "Creating account…" : "Create account"}
          </Pill>
        </form>
      )}
    </div>
  );
}
