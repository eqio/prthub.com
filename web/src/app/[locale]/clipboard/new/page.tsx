import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { ClipboardEditor } from "@/components/personal/Clipboard";
import { getMeta } from "@/lib/api";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";
import { loginUrl } from "@/lib/personal";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("New clipboard entry"), robots: { index: false, follow: false } };
}

export default async function NewClipPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  if (!(await getMeta()).user) redirect(loginUrl(locale, `/${locale}/clipboard/new`));
  return <ClipboardEditor entry={null} />;
}
