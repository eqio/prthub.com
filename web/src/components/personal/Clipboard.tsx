"use client";
import clsx from "clsx";
import { FileOutput, Pencil, Pin, PinOff, Plus, Search, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { call } from "@/lib/client";
import type { Clip } from "@/lib/personal";
import { CopyButton } from "../CopyButton";
import { useI18n } from "../I18nProvider";
import { useToast } from "../Toaster";
import { Badge, Button, buttonClass, inputClass } from "../ui";
import { fieldLabel, panel } from "./Favorites";

export function ClipboardList({ initial, q: q0, tag: tag0 }: { initial: Clip[]; q: string; tag: string }) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const [rows, setRows] = useState(initial);
  const [q, setQ] = useState(q0);
  const [tag, setTag] = useState(tag0);
  const [busy, setBusy] = useState<number | null>(null);
  const seq = useRef(0);
  const first = useRef(true);

  // Instant search (debounced); the URL keeps q/tag so reload and back keep the view.
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    const n = ++seq.current;
    const h = window.setTimeout(async () => {
      const qs = new URLSearchParams({ ...(q.trim() ? { q: q.trim() } : {}), ...(tag ? { tag } : {}) }).toString();
      try {
        const r = await call<Clip[]>(`/clipboard${qs ? `?${qs}` : ""}`);
        if (n === seq.current) setRows(r);
        window.history.replaceState(null, "", `/${locale}/clipboard/${qs ? `?${qs}` : ""}`);
      } catch { toast(t("Something went wrong. Please try again."), "error"); }
    }, 220);
    return () => window.clearTimeout(h);
  }, [q, tag, locale, t, toast]);

  async function act(id: number, fn: () => Promise<void>) {
    setBusy(id);
    try { await fn(); } catch { toast(t("Something went wrong. Please try again."), "error"); } finally { setBusy(null); }
  }
  const pin = (c: Clip) => act(c.id, async () => {
    const r = await call<Clip>(`/clipboard/${c.id}/pin`, { method: "POST" });
    setRows((xs) => [...xs.map((x) => (x.id === r.id ? r : x))].sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updated_at.localeCompare(a.updated_at)));
  });
  const remove = (c: Clip) => act(c.id, async () => {
    await call(`/clipboard/${c.id}`, { method: "DELETE" });
    setRows((xs) => xs.filter((x) => x.id !== c.id));
    toast(t("Deleted."));
  });
  const convert = (c: Clip) => act(c.id, async () => {
    const r = await call<{ edit_url: string }>(`/clipboard/${c.id}/convert?locale=${locale}`, { method: "POST" });
    toast(t("Converted to a private fragment. Your clipboard entry is unchanged."));
    window.location.assign(r.edit_url);
  });

  return (
    <div className="container-page py-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-3xl">
          <h1 className="text-2xl font-bold tracking-tight sm:text-[28px]">{t("My Clipboard")}</h1>
          <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{t("Private text you paste often — plain text, code or tab-separated rows. Available on every device you sign in to. Ordinary entries never use AI.")}</p>
        </div>
        <Link href={`/${locale}/clipboard/new`} className={buttonClass("primary", "md")}><Plus size={16} aria-hidden />{t("New entry")}</Link>
      </div>
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <div className="relative min-w-0 flex-1 sm:max-w-md">
          <Search size={16} aria-hidden className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-muted" />
          <label htmlFor="clip-q" className="sr-only">{t("Search clipboard")}</label>
          <input id="clip-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Search clipboard")}
                 autoComplete="off" className={clsx(inputClass, "ps-9")} />
        </div>
        {tag && (
          <span className="inline-flex items-center gap-1 rounded-full bg-brand-50 py-1 pe-1 ps-3 text-[13px] font-medium text-brand-700">
            #{tag}
            <button type="button" onClick={() => setTag("")} aria-label={t("Remove filter")} className="rounded-full p-1 hover:bg-brand-100"><X size={13} /></button>
          </span>
        )}
      </div>
      <div className="mt-5 grid grid-cols-[minmax(0,1fr)] gap-3" aria-live="polite">
        {rows.length === 0 && (
          <div className="rounded-xl border border-dashed border-line bg-surface px-6 py-12 text-center text-[14.5px] text-muted">
            {t("Your clipboard is empty or nothing matches.")}
          </div>
        )}
        {rows.map((c) => (
          <article key={c.id} className={clsx(panel, c.pinned && "border-brand/30")}>
            <div className="flex flex-wrap items-center gap-2">
              {c.pinned && <Badge tone="brand"><Pin size={11} aria-hidden className="me-1" />{t("Pinned")}</Badge>}
              <h2 className="min-w-0 truncate text-[15.5px] font-semibold">
                <Link href={`/${locale}/clipboard/${c.id}`} className="text-ink hover:text-brand-700 hover:underline">{c.title}</Link>
              </h2>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[12.5px] text-muted">
              {c.tags.map((tg) => (
                <button key={tg} type="button" onClick={() => setTag(tg)}
                        className="rounded-md bg-canvas px-2 py-0.5 hover:bg-brand-50 hover:text-brand-700">#{tg}</button>
              ))}
              <time dateTime={c.updated_at} className="tabular-nums">{new Date(c.updated_at).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" })}</time>
              {c.converted_item_id && <a href={`/${locale}/edit/${c.converted_item_id}/`} className="text-brand-700 hover:underline">{t("converted to fragment")}</a>}
            </div>
            <pre className="prompt-text mt-3 max-h-56 overflow-auto text-[13px]">{c.body}</pre>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <CopyButton text={() => c.body} ev={{ placement: "clipboard", mode: "entry" }} />
              <Button size="sm" disabled={busy === c.id} aria-pressed={c.pinned} onClick={() => pin(c)}>
                {c.pinned ? <PinOff size={14} aria-hidden /> : <Pin size={14} aria-hidden />}{c.pinned ? t("Unpin") : t("Pin")}
              </Button>
              <Link href={`/${locale}/clipboard/${c.id}`} className={buttonClass("secondary", "sm")}><Pencil size={14} aria-hidden />{t("Edit")}</Link>
              <Button size="sm" variant="ghost" disabled={busy === c.id} onClick={() => convert(c)}><FileOutput size={14} aria-hidden />{t("Convert to Prompt Fragment")}</Button>
              <span className="hidden flex-1 sm:block" />
              <Button size="sm" variant="danger" disabled={busy === c.id} onClick={() => remove(c)}><Trash2 size={14} aria-hidden />{t("Delete")}</Button>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

export function ClipboardEditor({ entry }: { entry: Clip | null }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const toast = useToast();
  const [title, setTitle] = useState(entry?.title ?? "");
  const [body, setBody] = useState(entry?.body ?? "");
  const [tags, setTags] = useState((entry?.tags ?? []).join(", "));
  const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!body.trim()) { toast(t("The entry is empty."), "error"); return; }
    setBusy(true);
    try {
      const json = { title, body, tags: tags.split(",").map((x) => x.trim()).filter(Boolean) };
      await call(entry ? `/clipboard/${entry.id}` : "/clipboard", { method: entry ? "PUT" : "POST", json });
      toast(t("Saved to My Clipboard."));
      router.push(`/${locale}/clipboard/`);
      router.refresh();
    } catch {
      toast(t("Something went wrong. Please try again."), "error");
      setBusy(false);
    }
  }
  return (
    <div className="container-page max-w-4xl py-8">
      <h1 className="text-2xl font-bold tracking-tight sm:text-[28px]">{entry ? t("Edit clipboard entry") : t("New clipboard entry")}</h1>
      <form onSubmit={save} className={clsx(panel, "mt-6 grid gap-4")}>
        <label className="block">
          <span className={fieldLabel}>{t("Title (optional — the first line is used)")}</span>
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} className={inputClass} />
        </label>
        <label className="block">
          <span className={fieldLabel}>{t("Text")}</span>
          <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={16} spellCheck={false} wrap="off" autoFocus={!entry}
                    className="w-full rounded-[10px] border border-slate-300 bg-surface px-3 py-2 font-mono text-[13.5px] leading-relaxed text-ink [tab-size:4] focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/15" />
          <span className="mt-1 block text-[12.5px] text-muted">{t("Whitespace, tabs, indentation and line breaks are kept exactly.")}</span>
        </label>
        <label className="block">
          <span className={fieldLabel}>{t("Tags (comma-separated)")}</span>
          <input value={tags} onChange={(e) => setTags(e.target.value)} className={inputClass} />
        </label>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" disabled={busy}>{t("Save")}</Button>
          <Link href={`/${locale}/clipboard/`} className={buttonClass("ghost", "md")}>{t("Cancel")}</Link>
        </div>
      </form>
    </div>
  );
}
