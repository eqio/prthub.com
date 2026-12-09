"use client";
import { usePathname, useRouter } from "next/navigation";
import { useI18n } from "./I18nProvider";
import { LOCALES } from "@/lib/i18n";

// Switching is immediate: no extra button. Django's language cookie is set too, so both apps agree.
export function LanguageSelect({ names }: { names: Record<string, string> }) {
  const { locale, t } = useI18n();
  const router = useRouter();
  const path = usePathname();
  return (
    <label className="relative">
      <span className="sr-only">{t("Interface language")}</span>
      <select
        value={locale}
        onChange={(e) => {
          const next = e.target.value;
          document.cookie = `django_language=${next}; path=/; max-age=31536000; samesite=lax`;
          const rest = path.split("/").slice(2).join("/");
          router.push(`/${next}/${rest}${window.location.search}`);
        }}
        className="h-9 w-32 cursor-pointer appearance-none truncate sm:w-40 rounded-lg border border-line bg-surface pe-8 ps-3 text-[13px] font-medium text-ink-2 hover:border-brand/40"
      >
        {LOCALES.map((c) => <option key={c} value={c}>{names[c]}</option>)}
      </select>
      <span aria-hidden className="pointer-events-none absolute end-2.5 top-1/2 -translate-y-1/2 text-[10px] text-muted">▼</span>
    </label>
  );
}
