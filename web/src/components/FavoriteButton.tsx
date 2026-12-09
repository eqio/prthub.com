"use client";
import { Star } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { call } from "@/lib/client";
import { useI18n } from "./I18nProvider";
import { useToast } from "./Toaster";
import { Button } from "./ui";

export function FavoriteButton({ id, initial, count, signedIn }: { id: string; initial: boolean; count: number; signedIn: boolean }) {
  const { locale, t } = useI18n();
  const router = useRouter();
  const toast = useToast();
  const [on, setOn] = useState(initial);
  const [n, setN] = useState(count);
  const [busy, setBusy] = useState(false);
  async function toggle() {
    if (!signedIn) { router.push(`/${locale}/login?next=${encodeURIComponent(window.location.pathname)}`); return; }
    setBusy(true);
    const prev = on;
    setOn(!prev); setN((x) => x + (prev ? -1 : 1));  // optimistic
    try {
      const r = await call<{ favorite: boolean; count: number }>(`/items/${id}/favorite`, { method: "POST" });
      setOn(r.favorite); setN(r.count);
      toast(r.favorite ? t("Added to favorites") : t("Removed from favorites"));
    } catch {
      setOn(prev); setN((x) => x + (prev ? 1 : -1)); toast(t("Something went wrong. Please try again."), "error");
    } finally { setBusy(false); }
  }
  return (
    <Button size="sm" onClick={toggle} disabled={busy} aria-pressed={on} className={on ? "border-amber-300 bg-amber-50 text-amber-800" : ""}>
      <Star size={15} aria-hidden className={on ? "fill-amber-400 stroke-amber-500" : ""} />
      {on ? t("Favorited") : t("Favorite")}
      <span className="tabular-nums text-muted">{n}</span>
    </Button>
  );
}
