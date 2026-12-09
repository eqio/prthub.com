import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PromptCard } from "@/components/PromptCard";
import { SearchBox } from "@/components/SearchBox";
import { Empty, buttonClass } from "@/components/ui";
import { getCategories, getItems, NotFound, type CategoryNode } from "@/lib/api";
import { isLocale, loadCatalog, makeT, type Locale } from "@/lib/i18n";

type SP = { q?: string; category?: string; tag?: string; kind?: string; sort?: string; page?: string };

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("Library"), robots: { index: false, follow: true } };
}

function href(locale: Locale, sp: SP, patch: Partial<SP>) {
  const next = { ...sp, ...patch };
  if (!("page" in patch)) delete next.page;
  const qs = new URLSearchParams(Object.entries(next).filter(([, v]) => v) as [string, string][]);
  return `/${locale}/search${qs.size ? `?${qs}` : ""}`;
}

function flatten(nodes: CategoryNode[], depth = 0): { id: string; name: string; depth: number }[] {
  return nodes.flatMap((n) => [{ id: n.id, name: n.name, depth }, ...flatten(n.children, depth + 1)]);
}

export default async function SearchPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const sp = await searchParams;
  const t = makeT((await loadCatalog(locale)).messages);
  let data;
  try {
    data = await getItems(locale, { q: sp.q, category: sp.category, tag: sp.tag, kind: sp.kind, sort: sp.sort, page: sp.page });
  } catch (e) {
    if (e instanceof NotFound) notFound();
    throw e;
  }
  const cats = flatten(await getCategories(locale));
  const kinds: [string, string][] = [["", t("All types")], ["prompt", t("Complete prompts")], ["fragment", t("Fragments")], ["composition", t("Compositions")]];
  const sorts: [string, string][] = sp.q ? [["", t("Relevance")], ["new", t("Newest")], ["popular", t("Most favorited")]] : [["", t("Newest")], ["popular", t("Most favorited")]];
  const chip = (active: boolean) => `rounded-full border px-3 py-1.5 text-[13px] font-medium transition ${active ? "border-brand bg-brand text-white" : "border-line bg-surface text-ink-2 hover:border-brand/40 hover:bg-brand-50"}`;
  const resultLabel = locale === "en" && data.count !== 1 ? `${data.count} results` : t("%(n)s result", { n: data.count });

  return (
    <div className="container-page grid gap-8 py-8 lg:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="min-w-0 lg:sticky lg:top-24 lg:h-fit" aria-label={t("Industry categories")}>
        <h2 className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-muted">{t("Industries")}</h2>
        <ul className="flex gap-1 overflow-x-auto pb-2 lg:flex-col lg:overflow-visible">
          <li><Link href={href(locale, sp, { category: "" })} className={`block shrink-0 whitespace-nowrap rounded-lg px-3 py-1.5 text-[14px] ${!sp.category ? "bg-brand-50 font-semibold text-brand-700" : "text-ink-2 hover:bg-surface"}`}>{t("All industries")}</Link></li>
          {cats.map((c) => (
            <li key={c.id}><Link href={href(locale, sp, { category: c.id })} style={{ paddingInlineStart: `${0.75 + c.depth * 0.9}rem` }}
              className={`block shrink-0 whitespace-nowrap rounded-lg py-1.5 pe-3 text-[14px] ${sp.category === c.id ? "bg-brand-50 font-semibold text-brand-700" : "text-ink-2 hover:bg-surface"}`}>{c.name}</Link></li>
          ))}
        </ul>
      </aside>
      <section className="min-w-0">
        <h1 className="sr-only">{t("Search prompts")}</h1>
        <SearchBox initial={sp.q ?? ""} />
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {kinds.map(([k, label]) => <Link key={k || "all"} href={href(locale, sp, { kind: k })} className={chip((sp.kind ?? "") === k)}>{label}</Link>)}
          <span className="mx-1 h-5 w-px bg-line" aria-hidden />
          {sorts.map(([k, label]) => <Link key={k || "def"} href={href(locale, sp, { sort: k })} className={chip((sp.sort ?? "") === k)}>{label}</Link>)}
        </div>
        <p className="mt-4 text-[13.5px] text-muted" role="status">
          {resultLabel}{data.elapsed_ms !== null && <span className="ms-2 tabular-nums">· {data.elapsed_ms} ms</span>}
        </p>
        {data.results.length ? (
          <div className="mt-3 grid gap-4 md:grid-cols-2">
            {data.results.map((it) => <PromptCard key={it.id} it={it} locale={locale} t={t} />)}
          </div>
        ) : (
          <div className="mt-3"><Empty>{sp.q ? t("Nothing matches yet. Try fewer words, another spelling or a parent category.") : t("No prompts here yet.")}</Empty></div>
        )}
        {data.pages > 1 && (
          <nav className="mt-8 flex items-center justify-center gap-3" aria-label={t("Pages")}>
            {data.page > 1 && <Link rel="prev" className={buttonClass("secondary", "sm")} href={href(locale, sp, { page: String(data.page - 1) })}>← {t("Previous")}</Link>}
            <span className="text-[13px] tabular-nums text-muted">{data.page} / {data.pages}</span>
            {data.page < data.pages && <Link rel="next" className={buttonClass("secondary", "sm")} href={href(locale, sp, { page: String(data.page + 1) })}>{t("Next")} →</Link>}
          </nav>
        )}
      </section>
    </div>
  );
}
