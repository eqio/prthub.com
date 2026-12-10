"use client";
import clsx from "clsx";
import { ArrowDown, ArrowUp, GripVertical, Lock, Plus, Search, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { emit } from "@/lib/analytics";
import { call } from "@/lib/client";
import type { ComposerState, DraftVar, FindResult, Part } from "@/lib/composer";
import { useI18n } from "../I18nProvider";
import { Button, inputClass } from "../ui";
import { useInsertTarget, type Act } from "./shared";

export const areaClass =
  "w-full rounded-[10px] border border-slate-300 bg-surface px-3 py-2 text-[14px] leading-relaxed text-ink " +
  "placeholder:text-muted focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/15";
export const panelClass = "rounded-xl border border-line bg-surface p-4 shadow-card sm:p-5";
export const h2Class = "text-[15px] font-semibold text-ink";

// ---------- quick find: library items (public + own) and clipboard entries, no model calls ----------
export function QuickFind({ act, addItem, insert }: { act: Act; addItem: (id: string) => void; insert: (text: string) => boolean }) {
  const { t, locale } = useI18n();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<FindResult | null>(null);
  const seq = useRef(0);
  useEffect(() => {
    const term = q.trim();
    if (!term) { setRes(null); return; }
    const n = ++seq.current;
    const h = window.setTimeout(async () => {
      try {
        const r = await call<FindResult>(`/composer/find?q=${encodeURIComponent(term)}&locale=${locale}`);
        if (n === seq.current) setRes(r);
      } catch { /* keep the last result */ }
    }, 220);
    return () => window.clearTimeout(h);
  }, [q, locale]);
  const doInsert = (text: string, _id: string) => { if (insert(text)) emit("composer_insert", { placement: "composer" }); };
  const empty = res && !res.items.length && !res.clips.length;
  return (
    <section className={panelClass} aria-labelledby="qf-label">
      <label id="qf-label" htmlFor="qf" className="mb-2 block text-[13px] font-semibold text-ink-2">{t("Quick find")}</label>
      <div className="relative">
        <Search size={16} aria-hidden className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-muted" />
        <input id="qf" type="search" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off"
               placeholder={t("Search terms")} className={clsx(inputClass, "ps-9")} />
      </div>
      <div aria-live="polite">
        {empty && <p className="mt-3 text-[13.5px] text-muted">{t("Nothing found.")}</p>}
        {res && res.items.length > 0 && (
          <FindList title={t("From the library")} rows={res.items.map((i) => ({ key: `i${i.id}`, title: i.title, body: i.body,
            add: () => addItem(i.id), insert: () => doInsert(i.body, i.id) }))} />
        )}
        {res && res.clips.length > 0 && (
          <FindList title={t("My Clipboard")} rows={res.clips.map((c) => ({ key: `c${c.id}`, title: c.title, body: c.body,
            add: () => act("/composer/text", { method: "POST", json: { text: c.body } }), insert: () => doInsert(c.body, `clip:${c.id}`) }))} />
        )}
      </div>
    </section>
  );
}

function FindList({ title, rows }: { title: string; rows: { key: string; title: string; body: string; add: () => void; insert: () => void }[] }) {
  const { t } = useI18n();
  return (
    <div className="mt-4">
      <h3 className="mb-1.5 text-[12px] font-semibold uppercase tracking-wide text-muted">{title}</h3>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {rows.map((r) => (
          <li key={r.key} className="flex items-center gap-3 px-3 py-2.5">
            <div className="min-w-0 flex-1">
              <p className="truncate text-[14px] font-medium text-ink">{r.title}</p>
              <p className="truncate text-[12.5px] text-muted">{r.body}</p>
            </div>
            <Button size="sm" variant="primary" onClick={r.add}><Plus size={14} aria-hidden />{t("Add")}</Button>
            <Button size="sm" onClick={r.insert}>{t("Insert")}</Button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------- ordered parts ----------
export function Parts({ s, act, busy }: { s: ComposerState; act: Act; busy: boolean }) {
  const { t } = useI18n();
  const [order, setOrder] = useState<number[] | null>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const parts = order ? order.map((id) => s.parts.find((p) => p.id === id)).filter((p): p is Part => !!p) : s.parts;
  useEffect(() => setOrder(null), [s.parts]);
  function over(e: React.DragEvent, id: number) {
    if (drag === null || drag === id) return;
    e.preventDefault();
    const ids = parts.map((p) => p.id).filter((x) => x !== drag);
    ids.splice(ids.indexOf(id) + (parts.findIndex((p) => p.id === id) > parts.findIndex((p) => p.id === drag) ? 1 : 0), 0, drag);
    setOrder(ids);
  }
  function drop() {
    const ids = parts.map((p) => p.id);
    setDrag(null);
    if (ids.join() !== s.parts.map((p) => p.id).join()) void act("/composer/reorder", { method: "POST", json: { ids } });
  }
  return (
    <section className={panelClass} aria-labelledby="parts-h">
      <h2 id="parts-h" className={clsx(h2Class, "flex items-center gap-2")}>
        {t("Ordered fragments")}
        <span className="rounded-full bg-brand-50 px-2 py-0.5 text-[12px] font-semibold tabular-nums text-brand-700">{s.parts.length}</span>
      </h2>
      <ol className="mt-3 grid grid-cols-[minmax(0,1fr)] gap-2">
        {parts.map((p, i) => (
          <li key={p.id} onDragOver={(e) => over(e, p.id)} onDrop={drop}
              className={clsx("rounded-xl border bg-surface p-3 transition-shadow",
                p.keep_verbatim ? "border-violet-300 bg-violet-50/40" : "border-line",
                drag === p.id && "opacity-60 shadow-lift")}>
            <PartRow p={p} index={i} last={i === parts.length - 1} act={act} busy={busy}
                     onDragStart={() => setDrag(p.id)} onDragEnd={() => { if (drag !== null) drop(); }} />
          </li>
        ))}
      </ol>
      <AddOwn act={act} busy={busy} />
    </section>
  );
}

function PartRow({ p, index, last, act, busy, onDragStart, onDragEnd }: {
  p: Part; index: number; last: boolean; act: Act; busy: boolean; onDragStart: () => void; onDragEnd: () => void;
}) {
  const { t, locale } = useI18n();
  const [text, setText] = useState(p.text);
  useEffect(() => setText(p.text), [p.text]);
  const icon = "h-8 w-8 px-0";
  return (
    <>
      <div className="flex items-center gap-2">
        <span draggable onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(p.id)); onDragStart(); }}
              onDragEnd={onDragEnd} title={t("Move")} className="hidden cursor-grab text-muted hover:text-ink sm:block" aria-hidden>
          <GripVertical size={16} />
        </span>
        <span className={clsx("inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[12px] font-bold tabular-nums",
          p.keep_verbatim ? "bg-violet-600 text-white" : "bg-slate-100 text-ink-2")}>{index + 1}</span>
        <div className="flex min-w-0 flex-1 items-baseline gap-2">
          {p.kind === "fragment" && p.item_id ? (
            <>
              <a href={`/${locale}/p/${p.item_id}/`} className="min-w-0 truncate text-[14px] font-semibold text-ink hover:text-brand-700 hover:underline">{p.title}</a>
              <small className="hidden shrink-0 text-[12px] text-muted sm:inline">r{p.revision} · {p.author}</small>
            </>
          ) : <span className="min-w-0 truncate text-[14px] font-semibold text-ink">{t("Own text")}</span>}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button size="sm" className={icon} disabled={busy || index === 0} aria-label={t("Move up")} title={t("Move up")}
                  onClick={() => act(`/composer/parts/${p.id}/move`, { method: "POST", json: { direction: "up" } })}><ArrowUp size={15} /></Button>
          <Button size="sm" className={icon} disabled={busy || last} aria-label={t("Move down")} title={t("Move down")}
                  onClick={() => act(`/composer/parts/${p.id}/move`, { method: "POST", json: { direction: "down" } })}><ArrowDown size={15} /></Button>
          <Button size="sm" aria-pressed={p.keep_verbatim} title={t("Keep verbatim")} disabled={busy}
                  className={clsx("px-2 sm:px-3", p.keep_verbatim && "border-violet-300 bg-violet-100 text-violet-800 hover:bg-violet-100")}
                  onClick={() => act(`/composer/parts/${p.id}`, { method: "PATCH", json: { keep_verbatim: !p.keep_verbatim } })}>
            <Lock size={14} aria-hidden /><span className="hidden sm:inline">{t("Keep verbatim")}</span>
            <span className="sr-only sm:hidden">{t("Keep verbatim")}</span>
          </Button>
          <Button size="sm" variant="danger" className={icon} disabled={busy} aria-label={t("Remove")} title={t("Remove")}
                  onClick={() => act(`/composer/parts/${p.id}`, { method: "DELETE" })}><X size={15} /></Button>
        </div>
      </div>
      {p.kind === "fragment" ? (
        <pre className="prompt-text mt-2 max-h-40 overflow-auto px-3 py-2.5 text-[13px]">{p.text}</pre>
      ) : (
        <div className="mt-2">
          <label htmlFor={`pt-${p.id}`} className="sr-only">{t("Own text")}</label>
          <textarea id={`pt-${p.id}`} rows={3} value={text} onChange={(e) => setText(e.target.value)} className={areaClass} />
          {text !== p.text && (
            <div className="mt-2 flex justify-end">
              <Button size="sm" variant="primary" disabled={busy}
                      onClick={() => act(`/composer/parts/${p.id}`, { method: "PATCH", json: { text } })}>{t("Update")}</Button>
            </div>
          )}
        </div>
      )}
    </>
  );
}

export function AddOwn({ act, busy, standalone = false }: { act: Act; busy: boolean; standalone?: boolean }) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const ref = useInsertTarget("own", setText);
  const body = (
    <div className={clsx(standalone ? panelClass : "mt-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3")}>
      <label htmlFor="own-text" className="mb-1.5 block text-[13px] font-semibold text-ink-2">{t("Add your own text")}</label>
      <textarea id="own-text" ref={ref} rows={2} value={text} onChange={(e) => setText(e.target.value)} className={clsx(areaClass, "bg-surface")} />
      <div className="mt-2 flex justify-end">
        <Button size="sm" disabled={busy || !text.trim()}
                onClick={async () => { if (await act("/composer/text", { method: "POST", json: { text } })) setText(""); }}>
          <Plus size={14} aria-hidden />{t("Add")}
        </Button>
      </div>
    </div>
  );
  return body;
}

// ---------- newer revisions ----------
export function Upgrades({ s, act, busy }: { s: ComposerState; act: Act; busy: boolean }) {
  const { t } = useI18n();
  if (!s.upgrades.length) return null;
  return (
    <>
      {s.upgrades.map((u) => (
        <section key={u.part} className="rounded-xl border border-amber-200 bg-amber-50 p-4">
          <p className="text-[14px] text-amber-900"><strong>{t("Newer revision available")}:</strong> {u.title} r{u.from} → r{u.to}</p>
          <pre className="mt-2 max-h-48 overflow-auto rounded-lg bg-white/70 p-3 font-mono text-[12.5px] text-ink-2">{u.diff}</pre>
          <div className="mt-2"><Button size="sm" disabled={busy} onClick={() => act(`/composer/parts/${u.part}/upgrade`)}>{t("Upgrade this composition")}</Button></div>
        </section>
      ))}
    </>
  );
}

// ---------- goal, title and named variables ----------
export function Settings({ s, act, busy }: { s: ComposerState; act: Act; busy: boolean }) {
  const { t } = useI18n();
  const d = s.draft!;
  const [title, setTitle] = useState(d.title);
  const [goal, setGoal] = useState(d.goal);
  const [vars, setVars] = useState<DraftVar[]>(d.variables);
  useEffect(() => { setTitle(d.title); setGoal(d.goal); setVars(d.variables); }, [d.id, d.title, d.goal, d.variables]);
  const dirty = title !== d.title || goal !== d.goal || JSON.stringify(vars.filter((v) => v.name.trim())) !== JSON.stringify(d.variables);
  const setVar = (i: number, k: keyof DraftVar, v: string) => setVars((xs) => xs.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  return (
    <form className={panelClass} onSubmit={(e) => { e.preventDefault(); void act("/composer/settings", { method: "PUT", json: { title, goal, variables: vars.filter((v) => v.name.trim()) } }); }}>
      <h2 className={h2Class}>{t("Goal and variables")}</h2>
      <div className="mt-3 grid gap-3">
        <label className="block">
          <span className="mb-1.5 block text-[13px] font-semibold text-ink-2">{t("Title")}</span>
          <input className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-[13px] font-semibold text-ink-2">{t("Task goal (optional)")}</span>
          <textarea rows={2} className={areaClass} value={goal} onChange={(e) => setGoal(e.target.value)} />
        </label>
        <fieldset>
          <legend className="mb-1.5 text-[13px] font-semibold text-ink-2">{t("Named variables")}</legend>
          <div className="grid gap-2">
            {vars.map((v, i) => (
              <div key={i} className="flex min-w-0 gap-2">
                <input className={clsx(inputClass, "font-mono text-[14px]")} value={v.name} aria-label={t("Variable name")}
                       onChange={(e) => setVar(i, "name", e.target.value)} />
                <input className={inputClass} value={v.description ?? ""} aria-label={t("Description")} placeholder={t("Description")}
                       onChange={(e) => setVar(i, "description", e.target.value)} />
                <Button className="h-10 w-10 shrink-0 px-0" variant="ghost" aria-label={t("Remove")} title={t("Remove")}
                        onClick={() => setVars((xs) => xs.filter((_, j) => j !== i))}><Trash2 size={15} /></Button>
              </div>
            ))}
            <div><Button size="sm" variant="ghost" onClick={() => setVars((xs) => [...xs, { name: "", description: "" }])}>
              <Plus size={14} aria-hidden />{t("New variable name")}</Button></div>
          </div>
        </fieldset>
      </div>
      <div className="mt-4"><Button type="submit" size="sm" variant={dirty ? "primary" : "secondary"} disabled={busy || !dirty}>{t("Save goal and variables")}</Button></div>
    </form>
  );
}
