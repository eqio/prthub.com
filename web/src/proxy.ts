import { NextResponse, type NextRequest } from "next/server";
import { isLocale, negotiate } from "./lib/i18n";

const SID = "prt_sid", VID = "prt_vid", ID = /^[0-9a-f]{32}$/;
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

// 1. Locale-prefixed URLs everywhere (/en/..., /zh-hans/...). A bare path is redirected to the visitor's language:
//    Django's language cookie first, then Accept-Language.
// 2. Analytics session: the same prt_sid / prt_vid cookies Django uses. A first visit gets ids here, injected into
//    the request too, so the server-side API calls of this very render are logged under the same session.
export function proxy(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const sid = req.cookies.get(SID)?.value;
  const vid = req.cookies.get(VID)?.value;
  const ids = { sid: sid && ID.test(sid) ? sid : newId(), vid: vid && ID.test(vid) ? vid : newId() };
  const first = pathname.split("/")[1];
  let res: NextResponse;
  if (isLocale(first)) {
    const headers = new Headers(req.headers);
    req.cookies.set(SID, ids.sid);
    req.cookies.set(VID, ids.vid);
    headers.set("cookie", req.cookies.toString());
    headers.set("x-prthub-page", pathname + search);
    res = NextResponse.next({ request: { headers } });
  } else {
    const cookie = req.cookies.get("django_language")?.value;
    const locale = isLocale(cookie) ? cookie : negotiate(req.headers.get("accept-language"));
    const url = req.nextUrl.clone();
    url.pathname = `/${locale}${pathname === "/" ? "/" : pathname}`;
    url.search = search;
    res = NextResponse.redirect(url);
  }
  const secure = req.nextUrl.protocol === "https:" || req.headers.get("x-forwarded-proto") === "https";
  res.cookies.set(SID, ids.sid, { httpOnly: true, sameSite: "lax", secure, path: "/", maxAge: 30 * 60 });
  res.cookies.set(VID, ids.vid, { httpOnly: true, sameSite: "lax", secure, path: "/", maxAge: 365 * 86400 });
  return res;
}

export const config = {
  matcher: ["/((?!api|static|_next|favicon|robots.txt|sitemap|sitemaps|p/|.*\\.[a-z0-9]+$).*)"],
};
