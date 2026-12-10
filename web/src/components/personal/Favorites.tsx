"use client";
import clsx from "clsx";
import { FolderPlus, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { call } from "@/lib/client";
import type { FavCard, FavOverview } from "@/lib/personal";
import { AddToComposer } from "../AddToComposer";
import { CopyText } from "../CopyText";
import { FavoriteButton } from "../FavoriteButton";
import { useI18n } from "../I18nProvider";
import { kindLabel } from "../PromptCard";
import { useToast } from "../Toaster";
import { Badge, Button, inputClass } from "../ui";

export const panel = "rounded-xl border border-line bg-surface p-4 shadow-card sm:p-5";
export const fieldLabel = "mb-1.5 block text-[13px] font-semibold text-ink-2";

export function Favorites({ data }: { data: FavOverview }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const base = `/${locale}/favorites/`;

  async function run(fn: () => Promise<unknown>, ok?: string, then?: () => void) {
    setBusy(true);
    try {
      await fn();
      if (ok) toast(ok);
      if (then) then(); else router.refresh();
    } catch (e) {
      toast((e as { status?: number }).status === 400 ? t("Enter a folder name.") : t("Something went wrong. Please try again."), "error");
    } finally { setBusy(false); }
  }

  return (
    <div className="container-page py-8">
      <h1 className="text-2xl font-bold tracking-tight sm:text-[28px]">
        {t("Favorites")}{data.current && <span className="text-ink-2">: {data.current.name}</span>}
      </h1>
      <div className="mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3">
          {data.items.length === 0 && (
            <div className="rounded-xl border border-dashed border-line bg-surface px-6 py-12 text-center text-[14.5px] text-muted">
              {t("No favorites yet. Use ☆ Favorite on any card or detail page.")}
            </div>
          )}
          {data.items.map((it) => (
            <FavRow key={it.fav_id} it={it} folders={data.folders} busy={busy}
                    onMove={(folder) => run(() => call(`/favorites/${it.fav_id}/move`, { method: "POST", json: { folder } }), t("Favorite moved."))} />
          ))}
          {data.unavailable > 0 && (
            <p className="text-[13.5px] text-muted">{t("No longer available (withdrawn or made private): %(n)s", { n: data.unavailable })}</p>
          )}
        </div>

        <aside className="grid gap-4">
          <section className={panel}>
            <h2 className="text-[15px] font-semibold text-ink">{t("Folders")}</h2>
            <ul className="mt-3 grid gap-0.5">
              <FolderLink href={base} active={!data.current} name={t("All favorites (default list)")} count={data.total} />
              {data.folders.map((f) => (
                <FolderLink key={f.id} href={`${base}?folder=${f.id}`} active={data.current?.id === f.id} name={f.name} count={f.count} />
              ))}
            </ul>
            <NameForm id="new-folder" label={t("New folder")} submit={t("Create")} icon={<FolderPlus size={14} aria-hidden />} busy={busy}
                      onSubmit={(name, reset) => run(() => call<{ id: number }>("/favorites/folders", { method: "POST", json: { name } })
                        .then((f) => { reset(); return f; }), t("Folder created."))} />
          </section>
          {data.current && (
            <section className={panel}>
              <NameForm key={data.current.id} id="rename-folder" label={t("Rename folder")} submit={t("Rename")} initial={data.current.name}
                        icon={<Pencil size={14} aria-hidden />} busy={busy}
                        onSubmit={(name) => run(() => call(`/favorites/folders/${data.current!.id}`, { method: "PATCH", json: { name } }))} />
              <div className="mt-4 border-t border-line pt-4">
                <Button size="sm" variant="danger" disabled={busy}
                        onClick={() => run(() => call(`/favorites/folders/${data.current!.id}`, { method: "DELETE" }),
                          t("Folder deleted. Its favorites remain in your default list."), () => router.push(base))}>
                  <Trash2 size={14} aria-hidden />{t("Delete folder")}
                </Button>
              </div>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}

function FolderLink({ href, active, name, count }: { href: string; active: boolean; name: string; count: number }) {
  return (
    <li>
      <Link href={href} aria-current={active ? "page" : undefined}
            className={clsx("flex items-center justify-between gap-2 rounded-lg px-3 py-2 text-[14px]",
              active ? "bg-brand-50 font-semibold text-brand-700" : "text-ink-2 hover:bg-slate-50")}>
        <span className="truncate">{name}</span>
        <span className="shrink-0 text-[12px] tabular-nums text-muted">{count}</span>
      </Link>
    </li>
  );
}

function NameForm({ id, label, submit, initial = "", icon, busy, onSubmit }: {
  id: string; label: string; submit: string; initial?: string; icon: React.ReactNode; busy: boolean;
  onSubmit: (name: string, reset: () => void) => void;
}) {
  const [name, setName] = useState(initial);
  return (
    <form className="mt-4" onSubmit={(e) => { e.preventDefault(); if (name.trim()) onSubmit(name.trim(), () => setName("")); }}>
      <label htmlFor={id} className={fieldLabel}>{label}</label>
      <div className="flex gap-2">
        <input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={80} className={clsx(inputClass, "h-9 text-[14px]")} />
        <Button type="submit" size="sm" className="h-9" disabled={busy || !name.trim() || name.trim() === initial}>{icon}{submit}</Button>
      </div>
    </form>
  );
}

function FavRow({ it, folders, busy, onMove }: {
  it: FavCard; folders: FavOverview["folders"]; busy: boolean; onMove: (folder: number | null) => void;
}) {
  const { t, locale } = useI18n();
  return (
    <article className={panel}>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="brand">{kindLabel(it.kind, t)}</Badge>
        <Badge>{it.lang_name}</Badge>
        <span className="text-[12.5px] text-muted">{t("by")} {it.author}</span>
      </div>
      <h2 className="mt-2 text-[16px] font-semibold leading-snug">
        <Link href={`/${locale}/p/${it.id}/`} className="text-ink hover:text-brand-700 hover:underline">{it.title}</Link>
      </h2>
      {it.snippet && <p className="mt-1 line-clamp-2 text-[13.5px] leading-relaxed text-ink-2">{it.snippet}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <CopyText text={it.body} id={it.id} lang={it.lang} />
        <FavoriteButton id={it.id} initial={it.is_favorite} count={it.favorite_count} signedIn />
        <AddToComposer id={it.id} lang={it.lang} />
        <span className="hidden flex-1 sm:block" />
        <label htmlFor={`mv-${it.fav_id}`} className="sr-only">{t("Folder")}</label>
        <select id={`mv-${it.fav_id}`} value={it.folder_id ?? ""} disabled={busy}
                onChange={(e) => onMove(e.target.value ? Number(e.target.value) : null)}
                className={clsx(inputClass, "h-8 w-full text-[13px] sm:w-44")}>
          <option value="">{t("No folder")}</option>
          {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
      </div>
    </article>
  );
}
