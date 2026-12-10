import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Composer } from "@/components/composer/Composer";
import { api } from "@/lib/api";
import type { ComposerState } from "@/lib/composer";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";

// Private, per-visitor page: the current fuser lives in the visitor's Django session.
export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("Composer"), robots: { index: false, follow: false } };
}

export default async function ComposerPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const state = await api<ComposerState>("/composer", { locale });
  return <Composer initial={state} />;
}
