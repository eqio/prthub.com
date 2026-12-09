import { ArrowRight, Sparkles } from "lucide-react";
import Link from "next/link";
import { PromptCard } from "@/components/PromptCard";
import { SearchBox } from "@/components/SearchBox";
import { ButtonLink } from "@/components/ui";
import { getCategories, getItems } from "@/lib/api";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";
import { notFound } from "next/navigation";

export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT((await loadCatalog(locale)).messages);
  const [cats, latest, popular] = await Promise.all([
    getCategories(locale), getItems(locale, { sort: "new" }), getItems(locale, { sort: "popular" }),
  ]);
  return (
    <>
      <section className="relative overflow-hidden border-b border-line bg-gradient-to-b from-brand-50 via-white to-canvas">
        <div aria-hidden className="pointer-events-none absolute -top-32 start-1/2 h-80 w-[60rem] -translate-x-1/2 rounded-full bg-brand/10 blur-3xl rtl:translate-x-1/2" />
        <div className="container-page relative py-14 sm:py-20">
          <p className="mb-4 inline-flex items-center gap-1.5 rounded-full border border-brand/20 bg-white/70 px-3 py-1 text-[12.5px] font-medium text-brand-700">
            <Sparkles size={14} aria-hidden /> {t("Prompt library")}
          </p>
          <h1 className="max-w-3xl text-balance text-3xl font-bold leading-tight tracking-tight text-ink sm:text-[44px] sm:leading-[1.12]">
            {t("Prompts you can copy, save and combine.")}
          </h1>
          <p className="mt-4 max-w-2xl text-pretty text-[16.5px] leading-relaxed text-ink-2">
            {t("Find industry-specific AI prompts, copy them instantly, save fragments and combine them into complete prompts.")}
          </p>
          <div className="mt-8 max-w-2xl"><SearchBox size="lg" /></div>
          <p className="mt-3 text-[13px] text-muted">{t("Exact identifiers, aliases, partial words and typos all work. Searching never uses AI.")}</p>
        </div>
      </section>

      <section className="container-page py-12" aria-labelledby="ind-h">
        <div className="mb-5 flex items-end justify-between gap-4">
          <h2 id="ind-h" className="text-xl font-semibold tracking-tight">{t("Industries")}</h2>
          <Link href={`/${locale}/search`} className="text-sm font-medium text-brand-700 hover:underline">{t("All industries")}</Link>
        </div>
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {cats.map((c) => (
            <li key={c.id}>
              <Link href={`/${locale}/search?category=${c.id}`} className="group flex h-full flex-col rounded-xl border border-line bg-surface p-4 shadow-card transition hover:-translate-y-0.5 hover:border-brand/30 hover:shadow-lift">
                <span className="font-semibold text-ink group-hover:text-brand-700">{c.name}</span>
                {c.children.length > 0 && <span className="mt-1 line-clamp-2 text-[12.5px] text-muted">{c.children.map((k) => k.name).join(" · ")}</span>}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {[[t("Most favorited"), popular, "popular"], [t("Newest"), latest, "new"]].map(([title, page, sort]) => {
        const p = page as Awaited<ReturnType<typeof getItems>>;
        if (!p.results.length) return null;
        return (
          <section key={String(sort)} className="container-page pb-12" aria-label={String(title)}>
            <div className="mb-5 flex items-end justify-between gap-4">
              <h2 className="text-xl font-semibold tracking-tight">{String(title)}</h2>
              <ButtonLink href={`/${locale}/search?sort=${sort}`} variant="ghost" size="sm">{t("Library")} <ArrowRight size={15} aria-hidden className="rtl:rotate-180" /></ButtonLink>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {p.results.slice(0, 6).map((it) => <PromptCard key={it.id} it={it} locale={locale} t={t} />)}
            </div>
          </section>
        );
      })}
    </>
  );
}
