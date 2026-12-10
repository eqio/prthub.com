import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ClipboardList } from "@/components/personal/Clipboard";
import { api, Unauthorized } from "@/lib/api";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";
import { SignInFirst } from "@/components/personal/SignInFirst";
import type { Clip } from "@/lib/personal";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("My Clipboard"), robots: { index: false, follow: false } };
}

export default async function ClipboardPage({ params, searchParams }: {
  params: Promise<{ locale: string }>; searchParams: Promise<{ q?: string; tag?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { q = "", tag = "" } = await searchParams;
  let rows: Clip[];
  try {
    rows = await api<Clip[]>("/clipboard", { q: q.slice(0, 200), tag: tag.slice(0, 40) });
  } catch (e) {
    if (e instanceof Unauthorized) {
      const t = makeT((await loadCatalog(locale)).messages);
      return <SignInFirst kind="clipboard" locale={locale} t={t} next={`/${locale}/clipboard/`} />;
    }
    throw e;
  }
  return <ClipboardList initial={rows} q={q} tag={tag} />;
}
