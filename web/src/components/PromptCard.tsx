import Link from "next/link";
import type { Card as CardT } from "@/lib/api";
import type { Locale, T } from "@/lib/i18n";
import { CardActions } from "./CardActions";
import { Badge } from "./ui";

export function kindLabel(kind: string, t: T) {
  return kind === "fragment" ? t("Fragment") : kind === "composition" ? t("Composition") : t("Complete prompt");
}

/** `tagHref` builds a tag link from the current search (adds the tag to the active filters); default: a tag-only list. */
export function PromptCard({ it, locale, t, signedIn = false, tagHref }: {
  it: CardT; locale: Locale; t: T; signedIn?: boolean; tagHref?: (tag: string) => string;
}) {
  const tagLink = tagHref ?? ((tg: string) => `/${locale}/search?tag=${encodeURIComponent(tg)}`);
  return (
    <article className="group relative flex flex-col rounded-xl border border-line bg-surface p-5 shadow-card transition hover:border-brand/30 hover:shadow-lift">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <Badge tone="brand">{kindLabel(it.kind, t)}</Badge>
        {it.category && <Badge>{it.category.name}</Badge>}
        {it.fallback && <Badge tone="warn">{it.lang_name} · {t("original")}</Badge>}
      </div>
      <h3 lang={it.lang} className="text-[16.5px] font-semibold leading-snug text-ink">
        <Link href={`/${locale}/p/${it.id}/`} data-content={it.id} className="hover:text-brand-700 hover:underline">{it.title}</Link>
      </h3>
      <p lang={it.lang} className="mt-2 line-clamp-3 text-[14px] leading-relaxed text-ink-2">{it.snippet}</p>
      {it.tags.length > 0 && (
        <div className="mt-3 flex min-w-0 flex-wrap gap-1.5">
          {it.tags.slice(0, 4).map((tg) => (
            <Link key={tg.id} href={tagLink(tg.id)} className="truncate rounded-md bg-canvas px-2 py-0.5 text-xs text-muted hover:bg-brand-50 hover:text-brand-700">#{tg.name}</Link>
          ))}
        </div>
      )}
      <div className="mt-auto pt-4"><CardActions it={it} signedIn={signedIn} /></div>
    </article>
  );
}
