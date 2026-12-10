import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { FavoriteButton } from "@/components/FavoriteButton";
import { kindLabel } from "@/components/PromptCard";
import { Workbench } from "@/components/Workbench";
import { Badge, buttonClass } from "@/components/ui";
import { getItem, getMeta, NotFound } from "@/lib/api";
import { isLocale, loadCatalog, makeT, type Locale } from "@/lib/i18n";

async function load(locale: Locale, id: string) {
  try { return await getItem(locale, id); } catch (e) { if (e instanceof NotFound) notFound(); throw e; }
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string; id: string }> }): Promise<Metadata> {
  const { locale, id } = await params;
  if (!isLocale(locale)) return {};
  const d = await load(locale, id);
  return {
    title: d.title, description: (d.summary || d.body).slice(0, 155),
    robots: d.state === "published" && !d.fallback ? undefined : { index: false, follow: true },
    // One public URL per template and language — the trailing-slash form the sitemaps list.
    alternates: {
      canonical: `/${locale}/p/${d.id}/`,
      languages: Object.fromEntries(d.languages.filter((l) => isLocale(l.code)).map((l) => [l.code, `/${l.code}/p/${d.id}/`])),
    },
  };
}

export default async function Detail({ params }: { params: Promise<{ locale: string; id: string }> }) {
  const { locale, id } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT((await loadCatalog(locale)).messages);
  const [d, meta] = await Promise.all([load(locale, id), getMeta().catch(() => ({ user: null }))]);
  return (
    <div className="container-page py-8">
      <nav aria-label={t("Breadcrumb")} className="mb-5 text-[13px] text-muted">
        <Link href={`/${locale}/search`} className="hover:text-brand-700">{t("Library")}</Link>
        {d.category && <> <span className="mx-1.5">/</span><Link href={`/${locale}/search?category=${d.category.id}`} className="hover:text-brand-700">{d.category.name}</Link></>}
      </nav>
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_300px]">
        <article className="min-w-0">
          <div className="mb-3 flex flex-wrap items-center gap-1.5">
            <Badge tone="brand">{kindLabel(d.kind, t)}</Badge>
            <Badge>{d.lang_name}{d.fallback ? ` · ${t("original")}` : ""}</Badge>
            {d.needs_review && <Badge tone="warn">{t("This translation is flagged for review.")}</Badge>}
          </div>
          <h1 lang={d.lang} className="text-balance text-2xl font-bold leading-tight tracking-tight sm:text-[32px]">{d.title}</h1>
          {d.summary && <p lang={d.lang} className="mt-3 max-w-3xl text-[16px] leading-relaxed text-ink-2">{d.summary}</p>}
          {d.fallback && d.requested_locale && (
            <p className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-[14px] text-amber-900">
              {t("Showing the original (%(lang)s). The %(req)s version is not ready yet.", { lang: d.lang_name, req: d.requested_locale })}
            </p>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <FavoriteButton id={d.id} initial={d.is_favorite} count={d.favorite_count} signedIn={!!meta.user} />
            <a className={buttonClass("secondary", "sm")} href={`/${locale}/p/${d.id}/raw/?lang=${d.lang}`}>{t("Plain text")}</a>
          </div>
          <div className="mt-6"><Workbench id={d.id} body={d.body} variables={d.variables} lang={d.lang} /></div>
        </article>
        <aside className="space-y-4">
          <section className="rounded-xl border border-line bg-surface p-4 shadow-card">
            <h2 className="text-sm font-semibold">{t("Languages")}</h2>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {d.languages.map((l) => (
                <li key={l.code}>{isLocale(l.code)
                  ? <Link href={`/${l.code}/p/${d.id}/`} aria-current={l.code === d.lang ? "true" : undefined} className={`inline-block rounded-md px-2 py-1 text-[13px] ${l.code === d.lang ? "bg-brand text-white" : "bg-canvas text-ink-2 hover:bg-brand-50"}`}>{l.name}</Link>
                  : <span className="inline-block rounded-md bg-canvas px-2 py-1 text-[13px] text-muted">{l.name}</span>}</li>
              ))}
            </ul>
          </section>
          <section className="rounded-xl border border-line bg-surface p-4 shadow-card">
            <h2 className="text-sm font-semibold">{t("About")}</h2>
            <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5 text-[13.5px]">
              <dt className="text-muted">{t("Author")}</dt><dd>{d.author}</dd>
              <dt className="text-muted">{t("License")}</dt><dd>{d.license}</dd>
              {d.source && <><dt className="text-muted">{t("Source")}</dt><dd className="break-words">{d.source.url ? <a className="text-brand-700 hover:underline" href={d.source.url} rel="nofollow noopener">{d.source.platform}</a> : d.source.platform}{d.source.author ? ` · ${d.source.author}` : ""}</dd></>}
              <dt className="text-muted">{t("Revision")}</dt><dd>r{d.revision}</dd>
              {d.categories.length > 0 && <><dt className="text-muted">{t("Categories")}</dt><dd>{d.categories.map((c, i) => <span key={c.id}>{i > 0 && ", "}<Link className="text-brand-700 hover:underline" href={`/${locale}/search?category=${c.id}`}>{c.name}</Link></span>)}</dd></>}
            </dl>
            {d.attribution && <p className="mt-3 text-[12.5px] text-muted">{d.attribution}</p>}
          </section>
        </aside>
      </div>
    </div>
  );
}
