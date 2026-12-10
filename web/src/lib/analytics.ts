"use client";
// First-party analytics (R13), schema v1. Only allowlisted names and fields; never prompt, clipboard or search text,
// query strings or full URLs. Events wait in this browser until the server acknowledges them, so a collection
// outage loses nothing and a retry is stored once (event ids are unique). Opted-out browsers send nothing.

export type Placement = "card" | "detail" | "preview" | "composer" | "clipboard" | "editor" | "fused" | "other";
export type Mode = "template" | "values" | "plain" | "composition" | "ai_result" | "entry";
type Props = Record<string, string | number | boolean | string[] | undefined>;
type Ev = { id: string; name: string; ts: number; nav?: string; search?: string; flow?: string; props: Props };

const KEY = "prthub:evq";
const MAX_QUEUE = 200;
let nav = "";
let timer: number | undefined;
let flushing = false;

export const uid = () =>
  (crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("")).replace(/-/g, "");

export function optedOut(): boolean {
  if (typeof window === "undefined") return true;
  const n = navigator as Navigator & { globalPrivacyControl?: boolean };
  return n.globalPrivacyControl === true || navigator.doNotTrack === "1" || /(?:^|; )prt_optout=1/.test(document.cookie);
}

function load(): Ev[] {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]") as Ev[]; } catch { return []; }
}
function save(q: Ev[]) {
  try { localStorage.setItem(KEY, JSON.stringify(q.slice(-MAX_QUEUE))); } catch { /* storage full or private mode */ }
}

export function setNav(id: string) { nav = id; }
export function currentNav() { return nav; }

/** Queue one event. Sent in small batches shortly after, or when the page is hidden. */
export function emit(name: string, props: Props = {}, ctx: { search?: string; flow?: string } = {}) {
  if (optedOut()) return;
  const clean: Props = {};
  for (const [k, v] of Object.entries(props)) if (v !== undefined && v !== "") clean[k] = v;
  const q = load();
  q.push({ id: uid(), name, ts: Date.now(), nav: nav || undefined, ...ctx, props: clean });
  save(q);
  window.clearTimeout(timer);
  timer = window.setTimeout(() => void flush(), 800);
}

export async function flush() {
  if (flushing || optedOut()) return;
  const q = load();
  if (!q.length) return;
  flushing = true;
  const batch = q.slice(0, 25);
  try {
    const r = await fetch("/api/v1/events", {
      method: "POST", credentials: "same-origin", keepalive: true,
      headers: { "content-type": "application/json" }, body: JSON.stringify({ events: batch }),
    });
    if (r.ok || r.status === 400 || r.status === 403) {  // acknowledged (or never acceptable): drop from the queue
      const sent = new Set(batch.map((e) => e.id));
      save(load().filter((e) => !sent.has(e.id)));
      if (load().length) window.setTimeout(() => void flush(), 50);
    }
  } catch { /* offline or collection down: keep the batch, retry on the next page */ }
  finally { flushing = false; }
}

/** Page hidden: hand the queue to the browser (it may still be retried later; ids make that harmless). */
export function flushOnHide() {
  if (optedOut()) return;
  const q = load();
  if (q.length && navigator.sendBeacon) {
    navigator.sendBeacon("/api/v1/events", new Blob([JSON.stringify({ events: q.slice(0, 25) })], { type: "application/json" }));
  }
}

// ---------- search attribution ----------
type SearchCtx = { id: string; ids: string[]; offset: number };
let search: SearchCtx | null = null;
export function setSearch(s: SearchCtx | null) { search = s; }

/** The search a result came from (list page, or a detail page opened from it in this tab) and its position. */
export function searchContext(content?: string): { search?: string; position?: number } {
  if (!content) return {};
  if (search) {
    const i = search.ids.indexOf(content);
    if (i >= 0) return { search: search.id, position: search.offset + i + 1 };
  }
  try {
    const s = JSON.parse(sessionStorage.getItem(`prthub:sctx:${content}`) || "null") as { search: string; position: number } | null;
    if (s) return s;
  } catch { /* ignore */ }
  return {};
}
export function rememberOpen(content: string, ctx: { search?: string; position?: number }) {
  try { if (ctx.search) sessionStorage.setItem(`prthub:sctx:${content}`, JSON.stringify(ctx)); } catch { /* ignore */ }
}

// ---------- sign-in flows ----------
const FLOW = "prthub:flow";
export function startFlow(action: string) {
  const id = uid();
  try { sessionStorage.setItem(FLOW, JSON.stringify({ id, action })); } catch { /* ignore */ }
  emit("signin_prompt", { action }, { flow: id });
}
export function completeFlow(action: string) {
  try {
    const f = JSON.parse(sessionStorage.getItem(FLOW) || "null") as { id: string; action: string } | null;
    if (f && f.action === action) {
      sessionStorage.removeItem(FLOW);
      emit("flow_completed", { action }, { flow: f.id });
    }
  } catch { /* ignore */ }
}

/** Copy with attempt / success / failure events. Returns whether the clipboard write succeeded. */
export async function copyText(value: string, ev?: { placement: Placement; mode: Mode; content?: string; contentLocale?: string; outputLocale?: string; draft?: number }) {
  const ctx = ev ? searchContext(ev.content) : {};
  const props = ev ? { placement: ev.placement, mode: ev.mode, content: ev.content, position: ctx.position,
                       content_locale: ev.contentLocale, output_locale: ev.outputLocale, draft: ev.draft } : {};
  if (ev) emit("copy_attempt", props, { search: ctx.search });
  let ok = false;
  try {
    await navigator.clipboard.writeText(value);
    ok = true;
  } catch {
    try {
      const ta = Object.assign(document.createElement("textarea"), { value });
      document.body.appendChild(ta); ta.select();
      ok = document.execCommand("copy");
      ta.remove();
    } catch { ok = false; }
  }
  if (ev) emit(ok ? "copy_succeeded" : "copy_failed", props, { search: ctx.search });
  return ok;
}
