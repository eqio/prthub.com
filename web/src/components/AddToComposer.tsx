"use client";
import { Layers } from "lucide-react";
import { useState } from "react";
import { call } from "@/lib/client";
import { useI18n } from "./I18nProvider";
import { useToast } from "./Toaster";
import { Button } from "./ui";

export function AddToComposer({ id }: { id: string }) {
  const { t } = useI18n();
  const toast = useToast();
  const [parts, setParts] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  async function add() {
    setBusy(true);
    try {
      const r = await call<{ parts: number }>(`/composer/add/${id}`, { method: "POST" });
      setParts(r.parts);
      toast(`${t("Added to Composer")} (${r.parts})`);
    } catch {
      toast(t("Something went wrong. Please try again."), "error");
    } finally { setBusy(false); }
  }
  return (
    <Button size="sm" onClick={add} disabled={busy}>
      <Layers size={15} aria-hidden />{t("Add to Composer")}{parts !== null && <span className="tabular-nums text-muted">{parts}</span>}
    </Button>
  );
}
