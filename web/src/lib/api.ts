import "server-only";
import { cookies, headers as reqHeaders } from "next/headers";
import type { Locale } from "./i18n";

const ORIGIN = process.env.API_ORIGIN ?? "http://127.0.0.1:8001";

export type Tag = { id: string; name: string };
export type Card = {
  id: string; kind: "prompt" | "fragment" | "composition"; title: string; summary: string; snippet: string; body: string;
  lang: string; lang_name: string; fallback: boolean; category: Tag | null; tags: Tag[]; favorite_count: number;
  is_favorite: boolean; is_owner: boolean; state: string;
};
export type Page = {
  results: Card[]; count: number; page: number; pages: number; elapsed_ms: number | null; all_langs: boolean; query_class: string;
  filters: { category: Tag | null; tags: Tag[] };
};
export type CategoryNode = { id: string; name: string; count: number; children: CategoryNode[] };
export type Variable = { name: string; description?: string; default?: string };
export type Detail = Card & {
  revision: number; variables: Variable[]; languages: { code: string; name: string; status: string }[];
  license: string; attribution: string; author: string; categories: Tag[];
  source: { platform: string; url: string; author: string } | null; needs_review: boolean; requested_locale: string | null;
};
export type Meta = { user: { id: number; username: string; role: string } | null; csrf_token: string };

export class NotFound extends Error {}
export class Unauthorized extends Error {}

/** Server-side call to Django, forwarding the visitor's session cookie so private access rules apply. */
export async function api<T>(path: string, params: Record<string, string | number | undefined> = {}): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") qs.set(k, String(v));
  const jar = await cookies();
  const cookie = jar.getAll().map((c) => `${c.name}=${c.value}`).join("; ");
  const h = await reqHeaders();
  const ip = h.get("x-real-ip") ?? h.get("x-forwarded-for")?.split(",")[0] ?? "";
  const res = await fetch(`${ORIGIN}/api/v1${path}${qs.size ? `?${qs}` : ""}`, {
    headers: { cookie, accept: "application/json", "x-forwarded-host": process.env.API_HOST ?? "www.prthub.com",
               "x-forwarded-proto": "https", "x-prthub-ssr": "1", "x-prthub-page": h.get("x-prthub-page") ?? "",
               "user-agent": h.get("user-agent") ?? "", "accept-language": h.get("accept-language") ?? "",
               // measurement choices and the synthetic-check marker must reach Django for server-render calls too
               ...Object.fromEntries(["sec-gpc", "dnt", "x-prthub-synthetic"].flatMap((k) => (h.get(k) ? [[k, h.get(k)!]] : []))),
               ...(ip ? { "x-real-ip": ip } : {}) },
    cache: "no-store",
  });
  if (res.status === 404) throw new NotFound(path);
  if (res.status === 401) throw new Unauthorized(path);
  if (!res.ok) throw new Error(`API ${path} -> ${res.status}`);
  return (await res.json()) as T;
}

export const getItems = (locale: Locale, p: Record<string, string | number | undefined> = {}) =>
  api<Page>("/items", { locale, ...p });
export const getItem = (locale: Locale, id: string) => api<Detail>(`/items/${encodeURIComponent(id)}`, { locale });
export const getCategories = (locale: Locale) => api<CategoryNode[]>("/categories", { locale });
export const getMeta = () => api<Meta>("/meta");
