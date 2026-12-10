"use client";
import { Layers } from "lucide-react";
import { useState } from "react";
import { emit, searchContext, type Placement } from "@/lib/analytics";
import { call } from "@/lib/client";
import { useI18n } from "./I18nProvider";
import { useToast } from "./Toaster";
import { Button } from "./ui";

/** Composer values live in this browser only, under the draft's key (same key the composer reads). */
export const draftValuesKey = (draft: number) => `prthub:vars:draft-${draft}`;

/** Adds the item in the content language the visitor is reading (`lang`). With `values`, the current variable values
 *  are carried into the composer's local preview — they are merged into this browser's storage, never sent. */
export function AddToComposer({ id, lang, values, label, variant = "secondary", placement = "other" }: {
  id: string; lang: string; values?: () => Record<string, string>; label?: string; variant?: "primary" | "secondary" | "ghost";
  placement?: Placement;
}) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const [parts, setParts] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  async function add() {
    setBusy(true);
    try {
      const r = await call<{ parts: number; draft: number; lang: string }>(`/composer/add/${id}?locale=${locale}&lang=${encodeURIComponent(lang)}`, { method: "POST" });
      const v = values ? Object.fromEntries(Object.entries(values()).filter(([, x]) => x)) : {};
      if (Object.keys(v).length) {
        try {
          const key = draftValuesKey(r.draft);
          localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key) || "{}"), ...v }));
        } catch { /* private mode: the template is still added */ }
      }
      const ctx = searchContext(id);
      emit("composer_item_added", { content: id, placement, position: ctx.position, content_locale: r.lang, with_values: !!values, draft: r.draft }, { search: ctx.search });
      setParts(r.parts);
      toast(`${t("Added to Composer")} (${r.parts})`);
    } catch {
      toast(t("Something went wrong. Please try again."), "error");
    } finally { setBusy(false); }
  }
  return (
    <Button size="sm" variant={variant} onClick={add} disabled={busy}>
      <Layers size={15} aria-hidden />{label ?? t("Add to Composer")}{parts !== null && <span className="tabular-nums text-muted">{parts}</span>}
    </Button>
  );
}
