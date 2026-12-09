// Interface strings come from Django's gettext catalogs (exported by scripts/export_web_messages.py), keyed by the
// English msgid. Missing keys fall back to English, and `%(name)s` placeholders are interpolated.
export const LOCALES = ["zh-hans", "zh-hant", "en", "ja", "ko", "de", "fr", "es", "pt", "it", "nl", "ru", "ar", "tr", "hi", "id", "vi", "th"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";

export type Catalog = {
  meta: { code: Locale; tag: string; name: string; rtl: boolean };
  messages: Record<string, string>;
};

export function isLocale(x: string | undefined | null): x is Locale {
  return !!x && (LOCALES as readonly string[]).includes(x);
}

const cache = new Map<Locale, Catalog>();
export async function loadCatalog(locale: Locale): Promise<Catalog> {
  const hit = cache.get(locale);
  if (hit) return hit;
  const mod = (await import(`../../messages/${locale}.json`)) as { default: Catalog };
  cache.set(locale, mod.default);
  return mod.default;
}

export type T = (msgid: string, vars?: Record<string, string | number>) => string;
export function makeT(messages: Record<string, string>): T {
  return (msgid, vars) => {
    const s = messages[msgid] || msgid;
    return vars ? s.replace(/%\((\w+)\)s/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : s;
  };
}

/** Pick the best launch locale from an Accept-Language header. */
export function negotiate(header: string | null): Locale {
  if (!header) return DEFAULT_LOCALE;
  const wanted = header.split(",").map((p) => p.split(";")[0].trim().toLowerCase());
  for (const w of wanted) {
    if (w.startsWith("zh")) return /hant|tw|hk|mo/.test(w) ? "zh-hant" : "zh-hans";
    const base = w.split("-")[0];
    if (isLocale(base)) return base;
  }
  return DEFAULT_LOCALE;
}
