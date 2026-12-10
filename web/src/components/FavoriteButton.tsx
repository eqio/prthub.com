"use client";
import { Star } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { completeFlow, startFlow } from "@/lib/analytics";
import { call } from "@/lib/client";
import { useI18n } from "./I18nProvider";
import { useToast } from "./Toaster";
import { Button } from "./ui";

export function FavoriteButton({ id, initial, count, signedIn, compact = false }: { id: string; initial: boolean; count: number; signedIn: boolean; compact?: boolean }) {
  const { locale, t } = useI18n();
  const router = useRouter();
  const toast = useToast();
  const [on, setOn] = useState(initial);
  const [n, setN] = useState(count);
  const [busy, setBusy] = useState(false);
  // Signed out: remember the intent, sign in, come back and finish it (only ever adds, never removes).
  const PENDING = "prthub:pending-favorite";
  useEffect(() => {
    if (!signedIn) return;
    try {
      if (sessionStorage.getItem(PENDING) !== id) return;
      sessionStorage.removeItem(PENDING);
    } catch { return; }
    if (!initial) void toggle();
  }, [signedIn, id]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function toggle() {
    if (!signedIn) {
      try { sessionStorage.setItem(PENDING, id); } catch { /* private mode: the visitor just signs in */ }
      startFlow("favorite");
      router.push(`/${locale}/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
      return;
    }
    setBusy(true);
    const prev = on;
    setOn(!prev); setN((x) => x + (prev ? -1 : 1));  // optimistic
    try {
      const r = await call<{ favorite: boolean; count: number }>(`/items/${id}/favorite`, { method: "POST" });
      setOn(r.favorite); setN(r.count);
      if (r.favorite) completeFlow("favorite");
      toast(r.favorite ? t("Added to favorites") : t("Removed from favorites"));
    } catch {
      setOn(prev); setN((x) => x + (prev ? 1 : -1)); toast(t("Something went wrong. Please try again."), "error");
    } finally { setBusy(false); }
  }
  return (
    <Button size="sm" variant={compact ? "ghost" : "secondary"} onClick={toggle} disabled={busy} aria-pressed={on}
            aria-label={compact ? `${on ? t("Favorited") : t("Favorite")} (${n})` : undefined} title={compact ? t("Favorite") : undefined}
            className={on ? "border-amber-300 bg-amber-50 text-amber-800" : ""}>
      <Star size={15} aria-hidden className={on ? "fill-amber-400 stroke-amber-500" : ""} />
      {!compact && (on ? t("Favorited") : t("Favorite"))}
      <span className="tabular-nums text-muted">{n}</span>
    </Button>
  );
}
