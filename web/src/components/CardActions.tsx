"use client";
import { Eye, X } from "lucide-react";
import { useRef } from "react";
import type { Card } from "@/lib/api";
import { AddToComposer } from "./AddToComposer";
import { CopyButton } from "./CopyButton";
import { FavoriteButton } from "./FavoriteButton";
import { useI18n } from "./I18nProvider";
import { Button } from "./ui";

/** The same actions on every card (home, library, industry lists): copy, quick preview, add, favorite. */
export function CardActions({ it, signedIn }: { it: Card; signedIn: boolean }) {
  const { t } = useI18n();
  const dlg = useRef<HTMLDialogElement>(null);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <CopyButton text={() => it.body} label={t("Copy template")} ev={{ placement: "card", mode: "template", content: it.id, contentLocale: it.lang }} />
      <Button size="sm" variant="ghost" onClick={() => dlg.current?.showModal()} aria-haspopup="dialog"><Eye size={15} aria-hidden />{t("Preview")}</Button>
      <AddToComposer id={it.id} lang={it.lang} variant="ghost" placement="card" />
      <FavoriteButton id={it.id} initial={it.is_favorite} count={it.favorite_count} signedIn={signedIn} compact />
      <dialog ref={dlg} aria-labelledby={`pv-${it.id}`} onClick={(e) => { if (e.target === dlg.current) dlg.current?.close(); }}
              className="m-auto w-[min(48rem,calc(100vw-2rem))] rounded-2xl border border-line bg-surface p-0 text-ink shadow-lift backdrop:bg-slate-900/40">
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
          <h2 id={`pv-${it.id}`} lang={it.lang} className="text-[16px] font-semibold leading-snug">{it.title}</h2>
          <button type="button" onClick={() => dlg.current?.close()} aria-label={t("Close")} className="rounded-lg p-1.5 text-muted hover:bg-canvas hover:text-ink"><X size={18} /></button>
        </div>
        <pre lang={it.lang} className="prompt-text m-5 max-h-[60vh] overflow-auto">{it.body}</pre>
        <div className="flex flex-wrap gap-2 px-5 pb-5">
          <CopyButton text={() => it.body} label={t("Copy template")} size="md" ev={{ placement: "preview", mode: "template", content: it.id, contentLocale: it.lang }} />
          <AddToComposer id={it.id} lang={it.lang} placement="preview" />
        </div>
      </dialog>
    </div>
  );
}
