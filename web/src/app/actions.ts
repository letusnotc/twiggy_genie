"use server";

import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

import { SESSION_COOKIE, backend, errorMessage, sessionToken } from "@/lib/backend";

// `values` echoes the submitted fields (never the password) so a failed submit doesn't wipe the form.
export type FormState = { error?: string; saved?: boolean; values?: Record<string, string | string[]> };

async function startSession(path: string, payload: unknown): Promise<FormState> {
  // Pass the visitor's IP so the backend's per-IP login limits see real clients, not this server.
  // The secret proves it comes from us; Vercel overwrites x-forwarded-for, so visitors can't fake it.
  const ip = (await headers()).get("x-forwarded-for") ?? "";
  const secret = process.env.WEB_PROXY_SECRET;
  const res = await backend(path, {
    method: "POST",
    body: JSON.stringify(payload),
    headers: ip && secret ? { "x-visitor-ip": ip, "x-web-secret": secret } : {},
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 429) return { error: "Too many attempts. Wait a minute and try again." };
    return { error: errorMessage(body, "Couldn't sign you in") };
  }
  const { token, expires_at } = body as { token: string; expires_at: string };
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    expires: new Date(expires_at),
  });
  return {};
}

const str = (f: FormData, k: string) => String(f.get(k) ?? "").trim();

export async function login(_: FormState, form: FormData): Promise<FormState> {
  const r = await startSession("/api/auth/login", { email: str(form, "email"), password: String(form.get("password") ?? "") });
  if (r.error) return { ...r, values: { email: str(form, "email") } };
  redirect("/chat");
}

export async function signup(_: FormState, form: FormData): Promise<FormState> {
  const r = await startSession("/api/auth/signup", {
    name: str(form, "name"),
    email: str(form, "email"),
    password: String(form.get("password") ?? ""),
    city: str(form, "city"),
    diet: str(form, "diet"),
    allergens: form.getAll("allergens").map(String),
    budget: Number(str(form, "budget") || 500),
    address: str(form, "address"),
  });
  if (r.error) {
    const values: Record<string, string | string[]> = {};
    for (const k of ["name", "email", "city", "diet", "budget", "address"]) values[k] = str(form, k);
    values.allergens = form.getAll("allergens").map(String);
    return { ...r, values };
  }
  redirect("/chat");
}

export async function logout(): Promise<void> {
  const token = await sessionToken();
  if (token) await backend("/api/auth/logout", { method: "POST", token }).catch(() => undefined);
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/login");
}

export async function deleteAccount(_: FormState, form: FormData): Promise<FormState> {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const res = await backend("/api/me", {
    method: "DELETE",
    token,
    body: JSON.stringify({ password: String(form.get("password") ?? "") }),
  });
  if (res.status === 401) redirect("/signout");
  if (res.status === 429) return { error: "Too many attempts. Wait a minute and try again." };
  if (!res.ok) return { error: errorMessage(await res.json().catch(() => null), "Couldn't delete your account") };
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/");
}

export async function updateProfile(_: FormState, form: FormData): Promise<FormState> {
  const token = await sessionToken();
  if (!token) redirect("/login");
  const res = await backend("/api/me", {
    method: "PATCH",
    token,
    body: JSON.stringify({
      name: str(form, "name"),
      city: str(form, "city"),
      diet: str(form, "diet"),
      allergens: form.getAll("allergens").map(String),
      budget: Number(str(form, "budget") || 500),
      address: str(form, "address"),
    }),
  });
  if (res.status === 401) redirect("/signout");
  // Echo what was sent so the form keeps it after React resets the form.
  const values: Record<string, string | string[]> = {};
  for (const k of ["name", "city", "diet", "budget", "address"]) values[k] = str(form, k);
  values.allergens = form.getAll("allergens").map(String);
  if (!res.ok) return { values, error: errorMessage(await res.json().catch(() => null), "Couldn't save your profile") };
  return { values, saved: true };
}
