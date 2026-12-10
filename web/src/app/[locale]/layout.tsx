import "../globals.css";
import type { Metadata, Viewport } from "next";
import { notFound } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { AnalyticsChoice } from "@/components/AnalyticsChoice";
import { PageViewTracker } from "@/components/Trackers";
import { Header } from "@/components/Header";
import { I18nProvider } from "@/components/I18nProvider";
import { Toaster } from "@/components/Toaster";
import { getMeta, type Meta } from "@/lib/api";
import { isLocale, LOCALES, loadCatalog, makeT } from "@/lib/i18n";

export const viewport: Viewport = { themeColor: "#0f766e", width: "device-width", initialScale: 1 };

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return {
    title: { default: t("PRTHub — industry prompts to copy, save and combine"), template: "%s · PRTHub" },
    description: t("Find industry-specific AI prompts, copy them instantly, save fragments and combine them into complete prompts."),
    icons: { icon: "/logo-mark.svg" },
    metadataBase: new URL(process.env.SITE_ORIGIN ?? "https://www.prthub.com"),
  };
}

export default async function LocaleLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const cat = await loadCatalog(locale);
  const t = makeT(cat.messages);
  let user: Meta["user"] = null;
  try { user = (await getMeta()).user; } catch { /* API down: render anonymously */ }
  const names: Record<string, string> = {};
  for (const c of LOCALES) names[c] = (await loadCatalog(c)).meta.name;
  return (
    <html lang={cat.meta.tag} dir={cat.meta.rtl ? "rtl" : "ltr"}>
      <body className="flex min-h-dvh flex-col">
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:shadow-lift">{t("Skip to content")}</a>
        <I18nProvider locale={locale} rtl={cat.meta.rtl} messages={cat.messages}>
          <Toaster>
            <Header locale={locale} t={t} user={user} names={names} />
            <main id="main" className="flex-1">{children}</main>
            <Suspense fallback={null}><PageViewTracker /></Suspense>
            <footer className="mt-16 border-t border-line bg-surface">
              <div className="container-page flex flex-col gap-2 py-8 text-[13px] leading-relaxed text-muted">
                <p><span className="font-semibold text-ink-2">PRTHub</span> · {t("Prompts you can copy, save and combine.")}</p>
                <p className="max-w-3xl">{t("AI features send only the text needed for the task to the configured provider (OpenAI by default). Browsing, searching, favorites, copying and reading translations never call a model.")}</p>
                <p className="max-w-3xl">{t("To improve PRTHub we log page requests and actions per browsing session (paths, ids and timings — never the text of your prompts or clipboard).")}</p>
                <AnalyticsChoice />
              </div>
            </footer>
          </Toaster>
        </I18nProvider>
      </body>
    </html>
  );
}

export function generateStaticParams() { return LOCALES.map((locale) => ({ locale })); }
export const dynamicParams = false;
