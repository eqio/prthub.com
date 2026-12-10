"use client";
import clsx from "clsx";
import { Link2, Plus, Star, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { emit } from "@/lib/analytics";
import { call } from "@/lib/client";
import { pending, type ComposerState } from "@/lib/composer";
import { CopyButton } from "../CopyButton";
import { useI18n } from "../I18nProvider";
import { useToast } from "../Toaster";
import { Button, buttonClass, inputClass } from "../ui";
import { AddOwn, Parts, QuickFind, Settings, Upgrades, panelClass } from "./Build";
import { ResultColumn } from "./Result";
import { InsertTargets, useInsert, type Act } from "./shared";

export function Composer({ initial }: { initial: ComposerState }) {
  return <InsertTargets><ComposerInner initial={initial} /></InsertTargets>;
}

function ComposerInner({ initial }: { initial: ComposerState }) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const insert = useInsert();
  const [s, setS] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(initial.notice);

  const act: Act = useCallback(async (path, init = { method: "POST" }) => {
    setBusy(true);
    try {
      const next = await call<ComposerState>(`${path}${path.includes("?") ? "&" : "?"}locale=${locale}`, init);
      setS(next);
      setNotice(next.notice);
      return next;
    } catch {
      toast(t("Something went wrong. Please try again."), "error");
      return null;
    } finally { setBusy(false); }
  }, [locale, t, toast]);

  const addItem = useCallback(async (id: string) => {
    try {
      const r = await call<{ parts: number; draft: number; lang: string }>(`/composer/add/${id}?locale=${locale}`, { method: "POST" });
      emit("composer_item_added", { content: id, placement: "composer", content_locale: r.lang, draft: r.draft });
      toast(`${t("Added to Composer")} (${r.parts})`);
      await act("/composer", { method: "GET" });
    } catch { toast(t("Something went wrong. Please try again."), "error"); }
  }, [act, locale, t, toast]);

  // A queued/running fusion is polled every 2 s until it settles (the job runs in the background worker).
  const run = s.run;
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!pending(run)) return;
    timer.current = window.setInterval(async () => {
      try { setS(await call<ComposerState>(`/composer?locale=${locale}`)); } catch { /* try again next tick */ }
    }, 2000);
    return () => window.clearInterval(timer.current);
  }, [run, locale]);

  const insertOrSay = (text: string) => {
    if (insert(text)) return true;
    toast(t("Something went wrong. Please try again."), "error");
    return false;
  };
  const d = s.draft;
  const hasParts = s.parts.length > 0;

  return (
    <div className="container-page py-8">
      <Head s={s} act={act} busy={busy} />
      <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-ink-2">
        {t("Collect fragments across categories, order them, add your own text, then copy the ordered original or fuse it with AI into one coherent prompt.")}
      </p>
      {notice && (
        <div role="status" className="mt-5 flex items-start gap-3 rounded-xl border border-brand/25 bg-brand-50 px-4 py-3 text-[14px] text-brand-700">
          <span className="flex-1">{notice}</span>
          <button type="button" onClick={() => setNotice("")} aria-label={t("Close")} className="text-brand-700/70 hover:text-brand-700"><X size={16} /></button>
        </div>
      )}
      <div className={clsx("mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-6", hasParts && "lg:grid-cols-[minmax(0,1fr)_minmax(0,440px)]")}>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-5">
          <QuickFind act={act} addItem={addItem} insert={insertOrSay} />
          {hasParts ? <Parts s={s} act={act} busy={busy} /> : (
            <>
              <div className="rounded-xl border border-dashed border-line bg-surface px-6 py-10 text-center text-[14.5px] text-muted">
                <p>{t("Your composition is empty. Use “Add to Composer” on any prompt or fragment.")}</p>
                <a href={`/${locale}/search`} className={buttonClass("secondary", "md", "mt-4")}>{t("Browse the library")}</a>
              </div>
              <AddOwn act={act} busy={busy} standalone />
            </>
          )}
          <Upgrades s={s} act={act} busy={busy} />
          {d && <Settings s={s} act={act} busy={busy} />}
        </div>
        {d && hasParts && (
          <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-5">
            <ResultColumn s={s} act={act} busy={busy} />
          </div>
        )}
      </div>
    </div>
  );
}

function Head({ s, act, busy }: { s: ComposerState; act: Act; busy: boolean }) {
  const { t, locale } = useI18n();
  const d = s.draft;
  const untitled = t("Untitled fuser");
  const [shareUrl, setShareUrl] = useState("");
  useEffect(() => setShareUrl(d?.share_url ? `${window.location.origin}${d.share_url}` : ""), [d?.share_url]);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2.5">
        <h1 className="me-2 text-2xl font-bold tracking-tight sm:text-[28px]">{t("Composer")}</h1>
        {s.signed_in ? (
          <>
            <label htmlFor="fuser" className="sr-only">{t("Fuser")}</label>
            <select id="fuser" disabled={busy} value={d?.id ?? ""} className={clsx(inputClass, "w-full font-semibold sm:w-64")}
                    onChange={(e) => e.target.value && act(`/composer/fusers/${e.target.value}/switch`)}>
              {!d && <option value="">{untitled}</option>}
              {s.fusers.map((f) => <option key={f.id} value={f.id}>{f.favorite ? "★ " : ""}{f.title || untitled} · {f.parts}</option>)}
            </select>
            {d && (
              <>
                <Button size="md" disabled={busy} aria-pressed={d.favorite} onClick={() => act(`/composer/fusers/${d.id}/favorite`)}
                        className={clsx(d.favorite && "border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-50")}>
                  <Star size={15} aria-hidden fill={d.favorite ? "currentColor" : "none"} />{d.favorite ? t("Favorited") : t("Favorite")}
                </Button>
                {!d.share_url && (
                  <Button size="md" disabled={busy || !s.parts.length} onClick={() => act(`/composer/fusers/${d.id}/share`, { method: "POST", json: { on: true } })}>
                    <Link2 size={15} aria-hidden />{t("Share")}
                  </Button>
                )}
              </>
            )}
            <span className="hidden flex-1 sm:block" />
            <a href={`/${locale}/composer/fusers/`} className={buttonClass("ghost", "md")}>{t("My fusers")}</a>
            <Button size="md" disabled={busy} onClick={() => act("/composer/new")}><Plus size={15} aria-hidden />{t("New fuser")}</Button>
          </>
        ) : <span className="text-[13.5px] text-muted">{t("Sign in to keep several fusers.")}</span>}
      </div>
      {d?.share_url && (
        <div className={clsx(panelClass, "mt-4 flex flex-wrap items-center gap-2 py-3 sm:py-3")}>
          <Link2 size={16} aria-hidden className="text-brand" />
          <label htmlFor="share-url" className="sr-only">{t("Share")}</label>
          <input id="share-url" readOnly value={shareUrl} onFocus={(e) => e.target.select()} className={clsx(inputClass, "h-9 min-w-0 flex-1 font-mono text-[13px]")} />
          <CopyButton text={() => shareUrl} variant="secondary" />
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(`/composer/fusers/${d.id}/share`, { method: "POST", json: { on: false } })}>{t("Stop sharing")}</Button>
        </div>
      )}
    </div>
  );
}
