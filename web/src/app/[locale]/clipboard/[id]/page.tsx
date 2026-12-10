import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { ClipboardEditor } from "@/components/personal/Clipboard";
import { api, NotFound, Unauthorized } from "@/lib/api";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";
import { loginUrl, type Clip } from "@/lib/personal";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("Edit clipboard entry"), robots: { index: false, follow: false } };
}

export default async function EditClipPage({ params }: { params: Promise<{ locale: string; id: string }> }) {
  const { locale, id } = await params;
  if (!isLocale(locale) || !/^\d+$/.test(id)) notFound();
  let entry: Clip;
  try {
    entry = await api<Clip>(`/clipboard/${id}`);
  } catch (e) {
    if (e instanceof Unauthorized) redirect(loginUrl(locale, `/${locale}/clipboard/${id}`));
    if (e instanceof NotFound) notFound();  // missing or someone else's: same answer
    throw e;
  }
  return <ClipboardEditor entry={entry} />;
}
