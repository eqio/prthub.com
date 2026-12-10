import { ClipboardList, Star } from "lucide-react";
import Link from "next/link";
import type { Locale, T } from "@/lib/i18n";
import { loginUrl } from "@/lib/personal";
import { buttonClass } from "../ui";

/** What a private tool stores, shown to signed-out visitors instead of a bare sign-in form. */
export function SignInFirst({ kind, locale, t, next }: { kind: "favorites" | "clipboard"; locale: Locale; t: T; next: string }) {
  const fav = kind === "favorites";
  const Icon = fav ? Star : ClipboardList;
  return (
    <div className="container-page max-w-2xl py-14 text-center">
      <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-700"><Icon size={24} aria-hidden /></span>
      <h1 className="text-2xl font-bold tracking-tight sm:text-[28px]">{fav ? t("Favorites") : t("My Clipboard")}</h1>
      <p className="mt-3 text-[15.5px] leading-relaxed text-ink-2">
        {fav ? t("Favorites keep a link to the original template, so you always get its latest published version. Sort them into folders.")
             : t("Private text you paste often — plain text, code or tab-separated rows. Available on every device you sign in to. Ordinary entries never use AI.")}
      </p>
      <p className="mt-2 text-[14px] text-muted">{t("Sign in to use it on every device. You come back here afterwards.")}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <Link href={loginUrl(locale, next)} className={buttonClass("primary", "md")}>{t("Sign in")}</Link>
        <a href={`/${locale}/accounts/register/?next=${encodeURIComponent(next)}`} className={buttonClass("secondary", "md")}>{t("Register")}</a>
      </div>
    </div>
  );
}
