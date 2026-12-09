import Image from "next/image";
import Link from "next/link";
import type { Meta } from "@/lib/api";
import { LOCALES, type Locale, type T } from "@/lib/i18n";
import { LanguageSelect } from "./LanguageSelect";
import { SearchBox } from "./SearchBox";
import { buttonClass } from "./ui";

export function Header({ locale, t, user, names }: { locale: Locale; t: T; user: Meta["user"]; names: Record<string, string> }) {
  // Composer, favorites and clipboard are still Django pages: plain <a> (no client routing or RSC prefetch).
  const nav: [string, string, boolean][] = [
    [t("Library"), `/${locale}/search`, true],
    [t("Composer"), `/${locale}/composer/`, false],
    [t("Favorites"), `/${locale}/favorites/`, false],
    [t("My Clipboard"), `/${locale}/clipboard/`, false],
  ];
  const Nav = ({ href, next, className, children }: { href: string; next: boolean; className: string; children: string }) =>
    next ? <Link href={href} className={className}>{children}</Link> : <a href={href} className={className}>{children}</a>;
  return (
    <header className="sticky top-0 z-40 border-b border-line/80 bg-white/85 backdrop-blur supports-[backdrop-filter]:bg-white/75">
      <div className="container-page flex h-16 items-center gap-4">
        <Link href={`/${locale}`} className="flex shrink-0 items-center gap-2.5" aria-label="PRTHub">
          <Image src="/logo-mark.svg" alt="" width={32} height={32} className="rounded-[9px] shadow-sm" priority />
          <span className="hidden flex-col leading-none sm:flex">
            <span className="text-[17px] font-extrabold tracking-tight text-ink">PRT<span className="text-brand">Hub</span></span>
            <span className="mt-1 hidden max-w-52 truncate text-[11px] text-muted 2xl:block">{t("Prompts you can copy, save and combine.")}</span>
          </span>
        </Link>
        <nav aria-label={t("Main")} className="hidden items-center gap-0.5 lg:flex">
          {nav.map(([label, href, next]) => (
            <Nav key={href} href={href} next={next} className="whitespace-nowrap rounded-lg px-3 py-2 text-[14px] font-medium text-ink-2 hover:bg-brand-50 hover:text-brand-700">{label}</Nav>
          ))}
        </nav>
        <div className="ms-auto hidden min-w-0 max-w-xs flex-1 xl:block"><SearchBox /></div>
        <div className="ms-auto flex shrink-0 items-center gap-2 xl:ms-0">
          <LanguageSelect names={names} />
          {user ? (
            <a href={`/${locale}/accounts/preferences/`} className={buttonClass("ghost", "sm")}>{user.username}</a>
          ) : (
            <>
              <Link href={`/${locale}/login`} className={buttonClass("ghost", "sm")}>{t("Sign in")}</Link>
              <span className="hidden sm:contents"><a href={`/${locale}/accounts/register/`} className={buttonClass("primary", "sm")}>{t("Register")}</a></span>
            </>
          )}
        </div>
      </div>
      <nav aria-label={t("Main")} className="container-page flex gap-1 overflow-x-auto pb-2 lg:hidden">
        {nav.map(([label, href, next]) => (
          <Nav key={href} href={href} next={next} className="shrink-0 rounded-lg px-3 py-1.5 text-[13.5px] font-medium text-ink-2 hover:bg-brand-50">{label}</Nav>
        ))}
      </nav>
    </header>
  );
}
export const localeNames = (catalogNames: Record<string, string>) => Object.fromEntries(LOCALES.map((c) => [c, catalogNames[c] ?? c]));
