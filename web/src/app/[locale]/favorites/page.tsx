import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { Favorites } from "@/components/personal/Favorites";
import { api, NotFound, Unauthorized } from "@/lib/api";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";
import { SignInFirst } from "@/components/personal/SignInFirst";
import type { FavOverview } from "@/lib/personal";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("Favorites"), robots: { index: false, follow: false } };
}

export default async function FavoritesPage({ params, searchParams }: {
  params: Promise<{ locale: string }>; searchParams: Promise<{ folder?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { folder } = await searchParams;
  let data: FavOverview;
  try {
    data = await api<FavOverview>("/favorites/overview", { locale, folder: folder && /^\d+$/.test(folder) ? folder : undefined });
  } catch (e) {
    if (e instanceof Unauthorized) {
      const t = makeT((await loadCatalog(locale)).messages);
      return <SignInFirst kind="favorites" locale={locale} t={t} next={`/${locale}/favorites/${folder ? `?folder=${folder}` : ""}`} />;
    }
    if (e instanceof NotFound) redirect(`/${locale}/favorites/`);  // a folder that is gone (or not yours)
    throw e;
  }
  return <Favorites data={data} />;
}
