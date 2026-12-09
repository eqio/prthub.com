"use client";
import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { track } from "@/lib/client";
import { useI18n } from "./I18nProvider";
import { useToast } from "./Toaster";
import { Button } from "./ui";

export function CopyButton({ text, label, variant = "primary", size = "sm", event }: { text: () => string; label?: string; variant?: "primary" | "secondary"; size?: "sm" | "md" | "lg"; event?: { kind: string; id: string } }) {
  const { t } = useI18n();
  const toast = useToast();
  const [done, setDone] = useState(false);
  async function copy() {
    const value = text();
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const ta = Object.assign(document.createElement("textarea"), { value });
      document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
    }
    setDone(true); toast(t("Copied"));
    if (event) track(event.kind, event.id, { chars: value.length });
    window.setTimeout(() => setDone(false), 1400);
  }
  return (
    <Button variant={variant} size={size} onClick={copy} aria-live="polite">
      {done ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />}
      {label ?? t("Copy")}
    </Button>
  );
}
