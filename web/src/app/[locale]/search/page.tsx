import clsx from "clsx";
import { X } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PromptCard } from "@/components/PromptCard";
import { SearchBox } from "@/components/SearchBox";
import { SearchTracker } from "@/components/Trackers";
import { Empty, buttonClass } from "@/components/ui";
import { getCategories, getItems, getMeta, NotFound, type CategoryNode } from "@/lib/api";
import { isLocale, loadCatalog, makeT, type Locale, type T } from "@/lib/i18n";
import { KEYS, searchHref, tagsOf, withTag, withoutTag, type SP } from "@/lib/searchUrl";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT((await loadCatalog(locale)).messages);
  return { title: t("Library"), robots: { index: false, follow: true } };
}

const DEPTH = ["ps-3", "ps-6", "ps-9", "ps-12"];  // no inline styles: the CSP allows only 'self' stylesheets

function contains(n: CategoryNode, id?: string): boolean {
  return !!id && (n.id === id || n.children.some((c) => contains(c, id)));
}

function Tree({ nodes, locale, sp, depth = 0 }: { nodes: CategoryNode[]; locale: Locale; sp: SP; depth?: number }) {
  return (
    <ul className="grid gap-0.5">
      {nodes.map((c) => {
        const active = sp.category === c.id;
        const row = (
          <Link href={searchHref(locale, sp, { category: c.id })} aria-current={active ? "page" : undefined}
                className={clsx("flex min-w-0 flex-1 items-center justify-between gap-2 rounded-lg py-1.5 pe-3 text-[14px]", DEPTH[Math.min(depth, 3)],
                  active ? "bg-brand-50 font-semibold text-brand-700" : "text-ink-2 hover:bg-surface", c.count === 0 && !active && "text-muted")}>
            <span className="truncate">{c.name}</span>
            <span className="shrink-0 text-[12px] tabular-nums text-muted">{c.count}</span>
          </Link>
        );
        return (
          <li key={c.id}>
            {c.children.length ? (
              <details open={contains(c, sp.category) || undefined} className="group/d">
                <summary className="flex cursor-pointer list-none items-center [&::-webkit-details-marker]:hidden">
                  {row}
                  <span aria-hidden className="ms-0.5 rounded p-1 text-muted transition group-open/d:rotate-90 rtl:rotate-180 rtl:group-open/d:rotate-90">›</span>
                </summary>
                <Tree nodes={c.children} locale={locale} sp={sp} depth={depth + 1} />
              </details>
            ) : row}
          </li>
        );
      })}
    </ul>
  );
}

function Industries({ cats, locale, sp, t }: { cats: CategoryNode[]; locale: Locale; sp: SP; t: T }) {
  return (
    <>
      <h2 className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-muted">{t("Industries")}</h2>
      <Link href={searchHref(locale, sp, { category: "" })}
            className={clsx("mb-0.5 block rounded-lg px-3 py-1.5 text-[14px]", !sp.category ? "bg-brand-50 font-semibold text-brand-700" : "text-ink-2 hover:bg-surface")}>
        {t("All industries")}
      </Link>
      <Tree nodes={cats} locale={locale} sp={sp} />
    </>
  );
}

export default async function SearchPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const raw = await searchParams;
  const sp: SP = Object.fromEntries([...KEYS, "page"].flatMap((k) => (typeof raw[k as keyof SP] === "string" && raw[k as keyof SP] ? [[k, raw[k as keyof SP]]] : [])));
  const t = makeT((await loadCatalog(locale)).messages);
  let data;
  try {
    data = await getItems(locale, { q: sp.q, category: sp.category, tag: sp.tag, kind: sp.kind, sort: sp.sort, page: sp.page, langs: sp.langs });
  } catch (e) {
    if (e instanceof NotFound) notFound();
    throw e;
  }
  const [cats, meta] = await Promise.all([getCategories(locale), getMeta().catch(() => ({ user: null }))]);
  const kinds: [string, string][] = [["", t("All types")], ["prompt", t("Complete prompts")], ["fragment", t("Fragments")], ["composition", t("Compositions")]];
  const sorts: [string, string][] = sp.q ? [["", t("Relevance")], ["new", t("Newest")], ["popular", t("Most favorited")]] : [["", t("Newest")], ["popular", t("Most favorited")]];
  const chip = (active: boolean) => clsx("rounded-full border px-3 py-1.5 text-[13px] font-medium transition", active ? "border-brand bg-brand text-white" : "border-line bg-surface text-ink-2 hover:border-brand/40 hover:bg-brand-50");

  // Active filters, each removable on its own.
  const active: [string, string][] = [];
  if (sp.q) active.push([`“${sp.q}”`, searchHref(locale, sp, { q: "" })]);
  if (sp.category) active.push([data.filters.category?.name ?? sp.category, searchHref(locale, sp, { category: "" })]);
  for (const tg of tagsOf(sp)) active.push([`#${data.filters.tags.find((x) => x.id === tg)?.name ?? tg}`, searchHref(locale, sp, { tag: withoutTag(sp, tg) })]);
  if (sp.kind) active.push([kinds.find(([k]) => k === sp.kind)?.[1] ?? sp.kind, searchHref(locale, sp, { kind: "" })]);
  if (sp.langs === "all") active.push([t("All languages"), searchHref(locale, sp, { langs: "" })]);
  const nFilters = active.length - (sp.q ? 1 : 0);

  return (
    <div className="container-page grid gap-8 py-8 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="hidden min-w-0 lg:sticky lg:top-24 lg:block lg:h-fit" aria-label={t("Industry categories")}>
        <Industries cats={cats} locale={locale} sp={sp} t={t} />
      </aside>
      <section className="min-w-0">
        <h1 className="sr-only">{t("Search prompts")}</h1>
        <SearchTracker results={data.count} ids={data.results.map((r) => r.id)} offset={(data.page - 1) * 20} qclass={data.query_class}
                       category={sp.category} tags={tagsOf(sp)} kind={sp.kind} sort={sp.sort} allLangs={sp.langs === "all"} page={data.page} />
        <SearchBox key={sp.q ?? ""} initial={sp.q ?? ""} keep={{ category: sp.category, tag: sp.tag, kind: sp.kind, sort: sp.sort, langs: sp.langs }} />
        <details className="mt-3 rounded-xl border border-line bg-surface lg:hidden">
          <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-2.5 text-[14px] font-semibold [&::-webkit-details-marker]:hidden">
            {t("Filters")}{nFilters > 0 && <span className="rounded-full bg-brand px-2 py-0.5 text-[12px] text-white tabular-nums">{nFilters}</span>}
          </summary>
          <div className="max-h-[60vh] overflow-auto border-t border-line p-3"><Industries cats={cats} locale={locale} sp={sp} t={t} /></div>
        </details>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {kinds.map(([k, label]) => <Link key={k || "all"} href={searchHref(locale, sp, { kind: k })} className={chip((sp.kind ?? "") === k)}>{label}</Link>)}
          <span className="mx-1 h-5 w-px bg-line" aria-hidden />
          {sorts.map(([k, label]) => <Link key={k || "def"} href={searchHref(locale, sp, { sort: k })} className={chip((sp.sort ?? "") === k)}>{label}</Link>)}
        </div>
        {active.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center gap-2" aria-label={t("Active filters")}>
            {active.map(([label, href]) => (
              <Link key={href} href={href} className="inline-flex max-w-full items-center gap-1 rounded-full bg-brand-50 py-1 pe-2 ps-3 text-[13px] font-medium text-brand-700 hover:bg-brand-100">
                <span className="truncate">{label}</span><X size={13} aria-hidden /><span className="sr-only">{t("Remove filter")}</span>
              </Link>
            ))}
            {active.length > 1 && <Link href={`/${locale}/search`} className="text-[13px] text-muted hover:text-brand-700 hover:underline">{t("Clear all")}</Link>}
          </div>
        )}
        <p className="mt-4 text-[13.5px] text-muted" role="status">
          {t("Results: %(n)s", { n: data.count })}{data.elapsed_ms !== null && <span className="ms-2 tabular-nums">· {data.elapsed_ms} ms</span>}
        </p>
        {data.results.length ? (
          <div className="mt-3 grid gap-4 md:grid-cols-2">
            {data.results.map((it) => (
              <PromptCard key={it.id} it={it} locale={locale} t={t} signedIn={!!meta.user}
                          tagHref={(tg) => searchHref(locale, sp, { tag: withTag(sp, tg) })} />
            ))}
          </div>
        ) : (
          <div className="mt-3">
            <Empty>
              <p>{sp.q ? t("Nothing matches yet. Try fewer words, another spelling or a parent category.") : t("No prompts here yet.")}</p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {sp.langs !== "all" && <Link href={searchHref(locale, sp, { langs: "all" })} className={buttonClass("primary", "sm")}>{t("View other languages")}</Link>}
                {active.length > 0 && <Link href={`/${locale}/search`} className={buttonClass("secondary", "sm")}>{t("Browse all")}</Link>}
              </div>
            </Empty>
          </div>
        )}
        {data.results.length > 0 && sp.langs !== "all" && (
          <p className="mt-6 text-center text-[13px] text-muted">
            <Link href={searchHref(locale, sp, { langs: "all" })} className="text-brand-700 hover:underline">{t("Also show prompts not yet translated")}</Link>
          </p>
        )}
        {data.pages > 1 && (
          <nav className="mt-8 flex items-center justify-center gap-3" aria-label={t("Pages")}>
            {data.page > 1 && <Link rel="prev" className={buttonClass("secondary", "sm")} href={searchHref(locale, sp, { page: String(data.page - 1) })}>← {t("Previous")}</Link>}
            <span className="text-[13px] tabular-nums text-muted">{data.page} / {data.pages}</span>
            {data.page < data.pages && <Link rel="next" className={buttonClass("secondary", "sm")} href={searchHref(locale, sp, { page: String(data.page + 1) })}>{t("Next")} →</Link>}
          </nav>
        )}
      </section>
    </div>
  );
}
