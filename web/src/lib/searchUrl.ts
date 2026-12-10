import type { Locale } from "./i18n";

// The library's whole search state lives in the URL, so Back/Forward, reload and shared links restore it exactly.
export type SP = { q?: string; category?: string; tag?: string; kind?: string; sort?: string; page?: string; langs?: string };
export const KEYS = ["q", "category", "tag", "kind", "sort", "langs"] as const;

export const tagsOf = (sp: SP) => (sp.tag ?? "").split(",").filter(Boolean);

/** Link to the library with `patch` applied to the current state (page resets unless given). */
export function searchHref(locale: Locale, sp: SP, patch: Partial<SP>) {
  const next: SP = { ...sp, ...patch };
  if (!("page" in patch)) delete next.page;
  const qs = new URLSearchParams();
  for (const k of [...KEYS, "page"] as const) if (next[k]) qs.set(k, String(next[k]));
  return `/${locale}/search${qs.size ? `?${qs}` : ""}`;
}

export const withTag = (sp: SP, tag: string) => Array.from(new Set([...tagsOf(sp), tag])).slice(0, 5).join(",");
export const withoutTag = (sp: SP, tag: string) => tagsOf(sp).filter((x) => x !== tag).join(",");
