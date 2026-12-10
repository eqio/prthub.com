"use client";
import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { useI18n } from "./I18nProvider";

type Suggestion = { id: string; title: string };

// Instant suggestions while typing; Enter searches; "/" or Ctrl/⌘+K focuses from anywhere.
/** `keep`: filters to keep when a new query is submitted (the library passes its active industry, tags, type, …). */
export function SearchBox({ initial = "", size = "md", autoFocus = false, keep }: {
  initial?: string; size?: "md" | "lg"; autoFocus?: boolean; keep?: Record<string, string | undefined>;
}) {
  const { locale, t } = useI18n();
  const router = useRouter();
  const [q, setQ] = useState(initial);
  const [items, setItems] = useState<Suggestion[]>([]);
  const [active, setActive] = useState(-1);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  const listId = useId();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = /input|textarea|select/i.test((e.target as HTMLElement).tagName);
      if ((e.key === "/" && !typing) || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")) {
        e.preventDefault(); ref.current?.focus(); ref.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) { setItems([]); return; }
    const ctl = new AbortController();
    const h = window.setTimeout(async () => {
      try {
        const r = await fetch(`/api/v1/suggest?locale=${locale}&q=${encodeURIComponent(term)}`, { signal: ctl.signal });
        if (r.ok) { setItems(await r.json()); setActive(-1); }
      } catch { /* aborted */ }
    }, 140);
    return () => { ctl.abort(); window.clearTimeout(h); };
  }, [q, locale]);

  const go = (term: string) => {
    setOpen(false);
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(keep ?? {})) if (v && k !== "q" && k !== "page") qs.set(k, v);
    if (term.trim()) qs.set("q", term.trim());
    router.push(`/${locale}/search${qs.size ? `?${qs}` : ""}`);
  };
  const big = size === "lg";
  return (
    <form role="search" className="relative w-full" onSubmit={(e) => { e.preventDefault(); if (active >= 0 && items[active]) router.push(`/${locale}/p/${items[active].id}/`); else if (q.trim() || keep) go(q); }}>
      <label htmlFor={`${listId}-q`} className="sr-only">{t("Search prompts")}</label>
      <Search aria-hidden className={`pointer-events-none absolute start-3.5 top-1/2 -translate-y-1/2 text-muted ${big ? "size-5" : "size-4"}`} />
      <input
        id={`${listId}-q`} ref={ref} value={q} autoFocus={autoFocus} autoComplete="off" spellCheck={false}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)} onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, items.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, -1)); }
          if (e.key === "Escape") setOpen(false);
        }}
        role="combobox" aria-expanded={open && items.length > 0} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        placeholder={t("e.g. RS-485, 运放, schematic review")}
        className={`w-full rounded-xl border border-slate-300 bg-surface ps-11 pe-16 text-ink shadow-sm placeholder:text-muted focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/15 ${big ? "h-14 text-[17px]" : "h-10 text-[14.5px]"}`}
      />
      <kbd className="pointer-events-none absolute end-3 top-1/2 hidden -translate-y-1/2 rounded-md border border-line bg-canvas px-1.5 py-0.5 text-[11px] font-medium text-muted sm:block">/</kbd>
      {open && items.length > 0 && (
        <ul id={listId} role="listbox" className="absolute inset-x-0 top-full z-30 mt-1.5 overflow-hidden rounded-xl border border-line bg-surface py-1 shadow-lift">
          {items.map((s, i) => (
            <li key={s.id} id={`${listId}-${i}`} role="option" aria-selected={i === active}>
              <a href={`/${locale}/p/${s.id}/`} onMouseDown={(e) => { e.preventDefault(); router.push(`/${locale}/p/${s.id}/`); }}
                 className={`block truncate px-4 py-2 text-[14px] ${i === active ? "bg-brand-50 text-brand-700" : "text-ink hover:bg-canvas"}`}>{s.title}</a>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}
