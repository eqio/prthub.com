"use client";
import clsx from "clsx";
import { AlertTriangle, CheckCircle2, Loader2, RotateCcw, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { fusionShown, pending, type ComposerState, type Conflict } from "@/lib/composer";
import { fill, namesIn } from "@/lib/vars";
import { draftValuesKey } from "../AddToComposer";
import { CopyButton } from "../CopyButton";
import { useI18n } from "../I18nProvider";
import { useToast } from "../Toaster";
import { Button, buttonClass, inputClass } from "../ui";
import { areaClass, h2Class, panelClass } from "./Build";
import { useInsertTarget, type Act } from "./shared";

// ---------- conflicting requirements: the author chooses, the model never guesses ----------
export function Conflicts({ s, act, busy }: { s: ComposerState; act: Act; busy: boolean }) {
  const { t } = useI18n();
  const list: Conflict[] = s.run?.state === "needs_choice" ? s.run.conflicts : !s.run ? s.conflicts : [];
  const [choice, setChoice] = useState<Record<string, string>>({});
  if (!list.length) return null;
  const labels = Object.fromEntries(s.parts.map((p, i) => [`p${p.id}`, `#${i + 1} ${p.kind === "fragment" ? p.title : t("Own text")}`]));
  const done = list.every((c) => choice[c.id]);
  return (
    <form role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-4"
          onSubmit={(e) => { e.preventDefault(); void act("/composer/fuse", { method: "POST", json: { decisions: choice } }); }}>
      <h2 className={clsx(h2Class, "flex items-center gap-2 text-amber-900")}><AlertTriangle size={16} aria-hidden />{t("Conflicting requirements")}</h2>
      {list.map((c) => (
        <fieldset key={c.id} className="mt-3">
          <legend className="text-[13px] font-semibold text-amber-900">{c.kind === "output_format" ? t("Output format conflict") : c.description}</legend>
          {(["a", "b"] as const).map((k) => (
            <label key={k} className="mt-1.5 flex items-start gap-2 rounded-lg bg-white/70 px-3 py-2 text-[13.5px] text-ink">
              <input type="radio" name={c.id} value={k} checked={choice[c.id] === k} className="mt-1 accent-brand"
                     onChange={() => setChoice((x) => ({ ...x, [c.id]: k }))} />
              <span><strong>{c[k].label || labels[c[k].part] || c[k].part}</strong> — “{c[k].text}”</span>
            </label>
          ))}
        </fieldset>
      ))}
      <div className="mt-3"><Button type="submit" variant="primary" size="sm" disabled={busy || !done || !s.ai_available}>{t("Apply my choice and fuse")}</Button></div>
    </form>
  );
}

// ---------- values for {{variables}}: this browser only ----------
function useValues(draftId: number) {
  const key = draftValuesKey(draftId);
  const [values, setValues] = useState<Record<string, string>>({});
  useEffect(() => { try { setValues(JSON.parse(localStorage.getItem(key) || "{}")); } catch { setValues({}); } }, [key]);
  const update = (v: Record<string, string>) => { setValues(v); try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* private mode */ } };
  return [values, update] as const;
}

export function ResultColumn({ s, act, busy }: { s: ComposerState; act: Act; busy: boolean }) {
  const { t, locale } = useI18n();
  const d = s.draft!;
  const run = s.run;
  const [tab, setTab] = useState<"original" | "fusion">(fusionShown(run) ? "fusion" : "original");
  useEffect(() => { if (fusionShown(run)) setTab("fusion"); }, [run?.id, run?.state]);  // eslint-disable-line react-hooks/exhaustive-deps
  const [values, setValues] = useValues(d.id);
  const names = useMemo(() => Array.from(new Set([...d.variables.map((v) => v.name), ...namesIn(s.assembled)])), [d.variables, s.assembled]);
  const desc = Object.fromEntries(d.variables.map((v) => [v.name, v.description ?? ""]));
  const hasVals = names.some((n) => values[n]);
  const tabBtn = (k: "original" | "fusion", label: React.ReactNode) => (
    <button type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={clsx("flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg text-[13.5px] font-semibold transition-colors",
              tab === k ? "bg-surface text-brand-700 shadow-card" : "text-muted hover:text-ink")}>{label}</button>
  );
  return (
    <>
      <Conflicts s={s} act={act} busy={busy} />
      <section className={panelClass} aria-label={t("Result")}>
        <div role="tablist" className="flex gap-1 rounded-xl border border-line bg-slate-50 p-1">
          {tabBtn("original", t("Ordered original"))}
          {tabBtn("fusion", <><Sparkles size={14} aria-hidden />{t("Fuse with AI")}</>)}
        </div>
        <div role="tabpanel" className="mt-4">
          {tab === "original" ? (
            <>
              <p className="mb-2 text-[13px] text-muted">{t("Always available — no AI needed.")}</p>
              <pre className="prompt-text max-h-[42vh] overflow-auto">{s.assembled}</pre>
              {hasVals && (
                <>
                  <h3 className="mb-2 mt-4 text-[13px] font-semibold text-ink-2">{t("Preview with your values")}</h3>
                  <pre className="prompt-text max-h-[30vh] overflow-auto">{fill(s.assembled, values)}</pre>
                </>
              )}
              <div className="mt-3">
                <CopyButton text={() => fill(s.assembled, values)} label={t("Copy ordered original")} size="md"
                            ev={{ placement: "composer", mode: "composition", draft: d.id }} />
              </div>
            </>
          ) : <Fusion s={s} act={act} busy={busy} values={values} />}
        </div>
      </section>

      {names.length > 0 && (
        <section className={panelClass}>
          <h2 className={h2Class}>{t("Your values (this device only)")}</h2>
          <p className="mt-1 text-[13px] text-muted">{t("Values such as customer names stay in this browser. They are used only for preview and copy, never saved or published.")}</p>
          <div className="mt-3 grid gap-3">
            {names.map((n) => (
              <label key={n} className="block min-w-0">
                <span className="mb-1 block truncate font-mono text-[12.5px] font-medium text-ink-2">{n}</span>
                <input className={inputClass} value={values[n] ?? ""} placeholder={desc[n] || n} autoComplete="off"
                       onChange={(e) => setValues({ ...values, [n]: e.target.value })} />
              </label>
            ))}
          </div>
          <div className="mt-3"><Button size="sm" variant="ghost" onClick={() => setValues({})}><RotateCcw size={14} aria-hidden />{t("Clear values")}</Button></div>
        </section>
      )}

      <SaveBox s={s} act={act} busy={busy} locale={locale} />
    </>
  );
}

function Fusion({ s, act, busy, values }: { s: ComposerState; act: Act; busy: boolean; values: Record<string, string> }) {
  const { t } = useI18n();
  const run = s.run;
  const d = s.draft!;
  const server = d.fused_text || run?.result_text || "";
  const [text, setText] = useState(server);
  useEffect(() => setText(server), [server, run?.id]);
  const ref = useInsertTarget("fused", setText);
  const v = run?.validation ?? {};
  const ready = run?.state === "ready";
  return (
    <div role="status">
      {!run && <p className="text-[13.5px] text-ink-2">{t("AI merges the ordered fragments into one coherent prompt. Protected terms, numbers and locked passages are checked afterwards.")}</p>}
      {pending(run) && (
        <p className="flex items-center gap-2 text-[13.5px] text-muted"><Loader2 size={16} className="animate-spin text-brand" aria-hidden />
          {t("Fusing… the ordered original stays available above.")}</p>
      )}
      {run?.state === "failed" && (
        <div className="rounded-lg bg-red-50 px-3 py-2.5 text-[13.5px] text-danger">
          {t("Fusion did not complete:")} {run.error}
          <p className="mt-1 text-ink-2">{t("Copy or edit the ordered original instead.")}</p>
        </div>
      )}
      {ready && (
        <>
          {v.ok ? (
            <p className="flex items-center gap-1.5 text-[13.5px] font-semibold text-emerald-700"><CheckCircle2 size={16} aria-hidden />{t("All protected text and locked passages are present.")}</p>
          ) : (
            <div className="rounded-lg bg-amber-50 px-3 py-2.5 text-[13.5px] text-amber-900">
              <p className="flex items-center gap-1.5 font-semibold"><AlertTriangle size={15} aria-hidden />{t("Check before confirming:")}</p>
              <p className="mt-1 flex flex-wrap gap-1.5">
                {(v.missing_literals ?? []).map((m) => <code key={m} className="rounded bg-white px-1.5 py-0.5 font-mono text-[12.5px]">{m}</code>)}
                {!!v.missing_locks?.length && <span>{t("locked passage missing")}</span>}
                {v.missing_english && <span>{t("English version missing")}</span>}
              </p>
            </div>
          )}
          {!!Object.keys(run.conflict_choices).length && <p className="mt-2 text-[13px] text-muted">{t("Your conflict decisions were applied.")}</p>}
          <label htmlFor="fused" className="mb-1.5 mt-3 block text-[13px] font-semibold text-ink-2">{t("Fused draft (editable)")}</label>
          <textarea id="fused" ref={ref} value={text} onChange={(e) => setText(e.target.value)} rows={14}
                    className={clsx(areaClass, "min-h-72 font-mono text-[13.5px]")} />
          <div className="mt-3 flex flex-wrap gap-2">
            <CopyButton text={() => fill(text, values)} label={t("Copy fused prompt")} size="md" ev={{ placement: "fused", mode: "ai_result", draft: d.id }} />
            <Button disabled={busy || text === server} onClick={() => act("/composer/accept", { method: "POST", json: { text } })}>{t("Accept edits")}</Button>
          </div>
        </>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <Button variant={ready ? "secondary" : "primary"} disabled={busy || pending(run) || !s.ai_available}
                onClick={() => act("/composer/fuse", { method: "POST", json: {} })}>
          <Sparkles size={15} aria-hidden />{ready ? t("Fuse again (same request)") : t("Fuse with AI")}
        </Button>
        {ready && <Button variant="ghost" disabled={busy || !s.ai_available}
                          onClick={() => act("/composer/fuse", { method: "POST", json: { regenerate: true } })}>{t("Regenerate (new request)")}</Button>}
        {!s.ai_available && <p className="w-full text-[13px] text-muted">{t("AI is not configured; copying the ordered original still works.")}</p>}
      </div>
    </div>
  );
}

function SaveBox({ s, act, busy, locale }: { s: ComposerState; act: Act; busy: boolean; locale: string }) {
  const { t } = useI18n();
  const toast = useToast();
  const run = s.run;
  const fusedOk = run?.state === "ready";
  const [use, setUse] = useState<"assembly" | "fused">(fusedOk ? "fused" : "assembly");
  useEffect(() => { if (!fusedOk) setUse("assembly"); }, [fusedOk]);
  const [confirm, setConfirm] = useState(false);
  const flagged = use === "fused" && fusedOk && !s.draft!.fused_ok;
  const [saving, setSaving] = useState(false);
  async function save() {
    setSaving(true);
    try {
      const r = await call<{ id: string }>(`/composer/save?locale=${locale}`, { method: "POST", json: { use, title: s.draft!.title, confirm_flagged: confirm } });
      toast(t("Composition saved privately."));
      window.location.assign(`/${locale}/p/${r.id}/`);
    } catch (e) {
      toast((e as { status?: number }).status === 409 ? t("The fused draft is flagged. Fix it, or confirm saving anyway.") : t("Something went wrong. Please try again."), "error");
      setSaving(false);
    }
  }
  const opt = (k: "assembly" | "fused", label: string, disabled = false) => (
    <label className={clsx("flex items-center gap-2.5 rounded-lg border px-3 py-2.5 text-[14px]",
      use === k ? "border-brand/40 bg-brand-50" : "border-line", disabled && "cursor-not-allowed opacity-50")}>
      <input type="radio" name="use" checked={use === k} disabled={disabled} onChange={() => setUse(k)} className="accent-brand" />{label}
    </label>
  );
  return (
    <section className={panelClass}>
      <h2 className={h2Class}>{t("Save")}</h2>
      {s.signed_in ? (
        <div className="mt-3 grid gap-2">
          {opt("assembly", t("Ordered original"))}
          {opt("fused", t("Accepted fused prompt"), !fusedOk)}
          {flagged && (
            <label className="flex items-center gap-2 text-[13.5px] text-amber-900">
              <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} className="accent-brand" />
              {t("Save even though the draft is flagged")}
            </label>
          )}
          <div className="mt-1"><Button variant="primary" disabled={busy || saving || (flagged && !confirm)} onClick={save}>{t("Save composition privately")}</Button></div>
        </div>
      ) : (
        <div className="mt-2">
          <p className="text-[13.5px] text-muted">{t("Sign in to save. Your selection is kept.")}</p>
          <a className={buttonClass("primary", "md", "mt-3")} href={`/${locale}/login?next=${encodeURIComponent(`/${locale}/composer/`)}`}>{t("Sign in")}</a>
        </div>
      )}
      <div className="mt-3 border-t border-line pt-3">
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => act("/composer/clear")}>{t("Start a new composition")}</Button>
      </div>
    </section>
  );
}
