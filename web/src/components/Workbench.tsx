"use client";
import { RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Variable } from "@/lib/api";
import { fill, namesIn } from "@/lib/vars";
import { AddToComposer } from "./AddToComposer";
import { CopyButton } from "./CopyButton";
import { useI18n } from "./I18nProvider";
import { Button, inputClass } from "./ui";

// Fill {{variables}} and see the result live. Values stay in this browser (localStorage), never on the server.
export function Workbench({ id, body, variables, lang }: { id: string; body: string; variables: Variable[]; lang: string }) {
  const { t } = useI18n();
  const names = useMemo(() => {
    const declared = variables.map((v) => v.name);
    return Array.from(new Set([...declared, ...namesIn(body)]));
  }, [body, variables]);
  const key = `prthub:vars:${id}`;
  const [values, setValues] = useState<Record<string, string>>({});
  useEffect(() => { try { setValues(JSON.parse(localStorage.getItem(key) || "{}")); } catch { /* ignore */ } }, [key]);
  useEffect(() => { localStorage.setItem(key, JSON.stringify(values)); }, [key, values]);
  const filled = fill(body, values);
  const desc = Object.fromEntries(variables.map((v) => [v.name, v.description ?? ""]));

  return (
    <div className="space-y-4">
      {names.length > 0 && (
        <section className="rounded-xl border border-line bg-surface p-4 shadow-card">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-ink">{t("Fill variables (kept on this device only)")}</h2>
            <Button size="sm" variant="ghost" onClick={() => setValues({})}><RotateCcw size={14} aria-hidden />{t("Clear values")}</Button>
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {names.map((n) => (
              <label key={n} className="block min-w-0">
                <span className="mb-1 block truncate font-mono text-[12.5px] font-medium text-ink-2">{n}</span>
                <input className={inputClass} value={values[n] ?? ""} placeholder={desc[n] || n} autoComplete="off"
                       onChange={(e) => setValues((v) => ({ ...v, [n]: e.target.value }))} />
              </label>
            ))}
          </div>
        </section>
      )}
      <pre className="prompt-text max-h-[65vh] overflow-auto">{renderHighlighted(filled)}</pre>
      <div className="flex flex-wrap gap-2">
        <CopyButton text={() => filled} label={names.length ? t("Copy with values") : t("Copy")} size="md" ev={{ placement: "detail", mode: names.length ? "values" : "plain", content: id, contentLocale: lang }} />
        {names.length > 0 && <CopyButton text={() => body} label={t("Copy template")} variant="secondary" size="md" ev={{ placement: "detail", mode: "template", content: id, contentLocale: lang }} />}
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
        {names.length > 0 ? (
          <>
            <AddToComposer id={id} lang={lang} placement="detail" label={t("Add template to Composer")} />
            <AddToComposer id={id} lang={lang} placement="detail" label={t("Add with current values")} values={() => values} />
            <p className="w-full text-[12.5px] text-muted">{t("The template keeps its placeholders. Values you carry over stay on this device and fill the Composer preview.")}</p>
          </>
        ) : <AddToComposer id={id} lang={lang} placement="detail" />}
      </div>
    </div>
  );
}

function renderHighlighted(text: string) {
  const parts = text.split(/(\{\{\s*[A-Za-z_][\w.\-]*\s*\}\})/g);
  return parts.map((p, i) => (i % 2 ? <mark key={i} className="bg-brand-100 text-brand-700">{p}</mark> : p));
}
