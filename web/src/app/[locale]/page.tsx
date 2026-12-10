import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PromptCard } from "@/components/PromptCard";
import { SearchBox } from "@/components/SearchBox";
import { ButtonLink } from "@/components/ui";
import { getCategories, getItems, getMeta, type Card } from "@/lib/api";
import { isLocale, loadCatalog, makeT } from "@/lib/i18n";

// Clickable examples under the search box: an identifier, a Chinese abbreviation and a task, as people really type them.
const EXAMPLES = ["RS-485", "运放", "原理图评审", "code review"];

export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT((await loadCatalog(locale)).messages);
  const [cats, latest, popular, meta] = await Promise.all([
    getCategories(locale), getItems(locale, { sort: "new" }), getItems(locale, { sort: "popular" }),
    getMeta().catch(() => ({ user: null })),
  ]);
  const signedIn = !!meta.user;
  // One working template in the first screen; then the lists without repeating anything already shown.
  const featured = popular.results.find((c) => c.kind === "prompt") ?? popular.results[0];
  const shown = new Set(featured ? [featured.id] : []);
  const take = (rows: Card[]) => rows.filter((c) => !shown.has(c.id)).slice(0, 6).map((c) => (shown.add(c.id), c));
  const lists: [string, Card[], string][] = [[t("Most favorited"), take(popular.results), "popular"], [t("Newest"), take(latest.results), "new"]];

  return (
    <>
      <section className="border-b border-line bg-gradient-to-b from-brand-50 via-white to-canvas">
        <div className="container-page grid items-center gap-8 py-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,30rem)] lg:py-12">
          <div className="min-w-0">
            <h1 className="max-w-2xl text-balance text-3xl font-bold leading-tight tracking-tight text-ink sm:text-[40px] sm:leading-[1.12]">
              {t("Prompts you can copy, save and combine.")}
            </h1>
            <p className="mt-3 max-w-xl text-pretty text-[16px] leading-relaxed text-ink-2">
              {t("Find industry-specific AI prompts, copy them instantly, save fragments and combine them into complete prompts.")}
            </p>
            <div className="mt-6 max-w-xl"><SearchBox size="lg" /></div>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
              <span className="text-muted">{t("Try:")}</span>
              {EXAMPLES.map((q) => (
                <Link key={q} href={`/${locale}/search?q=${encodeURIComponent(q)}`} className="rounded-full border border-line bg-surface px-3 py-1 font-medium text-ink-2 hover:border-brand/40 hover:text-brand-700">{q}</Link>
              ))}
            </div>
          </div>
          {featured && (
            <div className="min-w-0">
              <p className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-muted">{t("Try one now")}</p>
              <PromptCard it={featured} locale={locale} t={t} signedIn={signedIn} />
            </div>
          )}
        </div>
      </section>

      <section className="container-page py-10" aria-labelledby="ind-h">
        <div className="mb-4 flex items-end justify-between gap-4">
          <h2 id="ind-h" className="text-xl font-semibold tracking-tight">{t("Industries")}</h2>
          <Link href={`/${locale}/search`} className="text-sm font-medium text-brand-700 hover:underline">{t("Browse all")}</Link>
        </div>
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {cats.map((c) => (
            <li key={c.id}>
              <Link href={`/${locale}/search?category=${c.id}`} className="group flex h-full flex-col rounded-xl border border-line bg-surface px-4 py-3 shadow-card transition hover:border-brand/30 hover:shadow-lift">
                <span className="flex items-baseline justify-between gap-2">
                  <span className="truncate font-semibold text-ink group-hover:text-brand-700">{c.name}</span>
                  <span className="shrink-0 text-[12px] tabular-nums text-muted">{c.count}</span>
                </span>
                {c.children.length > 0 && <span className="mt-1 line-clamp-1 text-[12.5px] text-muted">{c.children.map((k) => k.name).join(" · ")}</span>}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {lists.map(([title, rows, sort]) => rows.length > 0 && (
        <section key={sort} className="container-page pb-12" aria-label={title}>
          <div className="mb-5 flex items-end justify-between gap-4">
            <h2 className="text-xl font-semibold tracking-tight">{title}</h2>
            <ButtonLink href={`/${locale}/search?sort=${sort}`} variant="ghost" size="sm">{t("Library")} <ArrowRight size={15} aria-hidden className="rtl:rotate-180" /></ButtonLink>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {rows.map((it) => <PromptCard key={it.id} it={it} locale={locale} t={t} signedIn={signedIn} />)}
          </div>
        </section>
      ))}
    </>
  );
}
