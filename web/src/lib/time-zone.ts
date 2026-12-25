/** Cookie with the browser's time zone, so server-drawn pages can suggest food for the user's hour. */
export const TZ_COOKIE = "tg_tz";
export const DEFAULT_TZ = "Asia/Kolkata";

export const browserTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || DEFAULT_TZ;

/** Saves the browser's time zone; true when the page was drawn for a different one. */
export function saveTimeZone(): boolean {
  const tz = browserTimeZone();
  const saved = document.cookie.split("; ").find((c) => c.startsWith(`${TZ_COOKIE}=`))?.slice(TZ_COOKIE.length + 1);
  if (tz === decodeURIComponent(saved ?? DEFAULT_TZ)) return false;
  const secure = location.protocol === "https:" ? "; secure" : "";
  document.cookie = `${TZ_COOKIE}=${encodeURIComponent(tz)}; path=/; max-age=31536000; samesite=lax${secure}`;
  return true;
}
