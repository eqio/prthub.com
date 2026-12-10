"use client";
import { useEffect, useState } from "react";
import { optedOut } from "@/lib/analytics";
import { call } from "@/lib/client";
import { useI18n } from "./I18nProvider";

/** Footer control: turn pseudonymous usage measurement off (or on again) for this browser. */
export function AnalyticsChoice() {
  const { t } = useI18n();
  const [off, setOff] = useState<boolean | null>(null);
  useEffect(() => setOff(optedOut()), []);
  if (off === null) return null;
  const gpc = (navigator as Navigator & { globalPrivacyControl?: boolean }).globalPrivacyControl === true;
  async function toggle() {
    try {
      await call(off ? "/analytics/optin" : "/analytics/optout", { method: "POST" });
      if (!off) localStorage.removeItem("prthub:evq");
      setOff(!off);
    } catch { /* keep the current state */ }
  }
  return (
    <p className="max-w-3xl">
      {off ? t("Usage analytics is off in this browser.") : t("Usage analytics is on in this browser.")}{" "}
      {!gpc && <button type="button" onClick={toggle} className="font-medium text-brand-700 underline-offset-2 hover:underline">{off ? t("Turn on") : t("Turn off")}</button>}
    </p>
  );
}
