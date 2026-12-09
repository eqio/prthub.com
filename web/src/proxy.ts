import { NextResponse, type NextRequest } from "next/server";
import { isLocale, negotiate } from "./lib/i18n";

// Locale-prefixed URLs everywhere (/en/..., /zh-hans/...). A bare path is redirected to the visitor's language:
// Django's language cookie first, then Accept-Language.
export function proxy(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const first = pathname.split("/")[1];
  if (isLocale(first)) return NextResponse.next();
  const cookie = req.cookies.get("django_language")?.value;
  const locale = isLocale(cookie) ? cookie : negotiate(req.headers.get("accept-language"));
  const url = req.nextUrl.clone();
  url.pathname = `/${locale}${pathname === "/" ? "/" : pathname}`;
  url.search = search;
  return NextResponse.redirect(url);
}

export const config = {
  matcher: ["/((?!api|static|_next|favicon|robots.txt|sitemap|sitemaps|p/|.*\\.[a-z0-9]+$).*)"],
};
