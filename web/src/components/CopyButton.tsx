"use client";
import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { copyText, type Mode, type Placement } from "@/lib/analytics";
import { useI18n } from "./I18nProvider";
import { useToast } from "./Toaster";
import { Button } from "./ui";

export type CopyEvent = { placement: Placement; mode: Mode; content?: string; contentLocale?: string; outputLocale?: string; draft?: number };

export function CopyButton({ text, label, variant = "primary", size = "sm", ev }: {
  text: () => string; label?: string; variant?: "primary" | "secondary"; size?: "sm" | "md" | "lg"; ev?: CopyEvent;
}) {
  const { t } = useI18n();
  const toast = useToast();
  const [done, setDone] = useState(false);
  async function copy() {
    if (await copyText(text(), ev)) {
      setDone(true); toast(t("Copied"));
      window.setTimeout(() => setDone(false), 1400);
    } else {
      toast(t("Something went wrong. Please try again."), "error");
    }
  }
  return (
    <Button variant={variant} size={size} onClick={copy} aria-live="polite">
      {done ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />}
      {label ?? t("Copy")}
    </Button>
  );
}
