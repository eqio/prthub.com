"use client";
import { createContext, useContext, useMemo, type ReactNode } from "react";
import { makeT, type Locale, type T } from "@/lib/i18n";

const Ctx = createContext<{ locale: Locale; t: T; rtl: boolean } | null>(null);

export function I18nProvider({ locale, rtl, messages, children }: { locale: Locale; rtl: boolean; messages: Record<string, string>; children: ReactNode }) {
  const value = useMemo(() => ({ locale, rtl, t: makeT(messages) }), [locale, rtl, messages]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useI18n outside I18nProvider");
  return v;
}
