import Link from "next/link";
import type { Card as CardT } from "@/lib/api";
import type { Locale, T } from "@/lib/i18n";
import { Badge } from "./ui";
import { CopyText } from "./CopyText";

export function kindLabel(kind: string, t: T) {
  return kind === "fragment" ? t("Fragment") : kind === "composition" ? t("Composition") : t("Complete prompt");
}

export function PromptCard({ it, locale, t }: { it: CardT; locale: Locale; t: T }) {
  return (
    <article className="group relative flex flex-col rounded-xl border border-line bg-surface p-5 shadow-card transition hover:-translate-y-0.5 hover:border-brand/30 hover:shadow-lift">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <Badge tone="brand">{kindLabel(it.kind, t)}</Badge>
        {it.category && <Badge>{it.category.name}</Badge>}
      </div>
      <h3 className="text-[16.5px] font-semibold leading-snug text-ink">
        <Link href={`/${locale}/p/${it.id}`} className="after:absolute after:inset-0 after:content-[''] hover:text-brand-700 focus-visible:outline-none">
          {it.title}
        </Link>
      </h3>
      <p className="mt-2 line-clamp-3 text-[14px] leading-relaxed text-ink-2">{it.snippet}</p>
      <div className="mt-auto flex items-center justify-between gap-3 pt-4">
        <div className="flex min-w-0 flex-wrap gap-1.5">
          {it.tags.slice(0, 3).map((tg) => (
            <Link key={tg.id} href={`/${locale}/search?tag=${tg.id}`} className="relative z-10 truncate rounded-md bg-canvas px-2 py-0.5 text-xs text-muted hover:bg-brand-50 hover:text-brand-700">#{tg.name}</Link>
          ))}
        </div>
        <div className="relative z-10 flex shrink-0 items-center gap-2">
          <span className="text-xs tabular-nums text-muted" title={t("Favorites")}>★ {it.favorite_count}</span>
          <CopyText text={it.body} id={it.id} />
        </div>
      </div>
    </article>
  );
}
