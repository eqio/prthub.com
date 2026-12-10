"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { emit, flush, flushOnHide, optedOut, rememberOpen, searchContext, setNav, setSearch, uid } from "@/lib/analytics";

const CAP_MS = 30 * 60 * 1000;
let replacedTo = "";  // a URL written by history.replaceState (live filters): not a new page view
let externalRef: string | null = null;

/** One page view per committed navigation: initial load, client navigation, Back/Forward, reload and a page shown
 *  again from the back-forward cache. Prefetch, polling, autocomplete and replaceState updates add none. Visible
 *  foreground time is reported per page view (capped), never as continuous activity. */
export function PageViewTracker() {
  const path = usePathname() ?? "";
  const params = useSearchParams();
  const key = `${path}?${params?.toString() ?? ""}`;
  const visible = useRef({ since: 0, total: 0 });

  useEffect(() => {
    if (typeof window === "undefined" || (window as Window & { __prtReplace?: boolean }).__prtReplace) return;
    (window as Window & { __prtReplace?: boolean }).__prtReplace = true;
    const orig = history.replaceState.bind(history);
    history.replaceState = (data: unknown, unused: string, url?: string | URL | null) => {
      if (url) {
        const u = new URL(String(url), location.href);
        if (u.pathname + u.search !== location.pathname + location.search) replacedTo = `${u.pathname}?${u.searchParams.toString()}`;
      }
      return orig(data, unused, url);
    };
    try {
      const r = document.referrer ? new URL(document.referrer) : null;
      externalRef = r && r.host !== location.host ? r.host : "";
    } catch { externalRef = ""; }
    void flush();  // anything left from an earlier page or an outage
  }, []);

  useEffect(() => {
    if (optedOut() || document.querySelector("[data-pv-skip]")) return;
    if (key === replacedTo) { replacedTo = ""; return; }
    const navId = uid();
    setNav(navId);
    const utm = Object.fromEntries(["utm_source", "utm_medium", "utm_campaign"].map((k) => [k, params?.get(k) ?? undefined]));
    emit("page_view", { path, ref: externalRef ?? undefined, ...(externalRef !== null ? utm : {}) });
    externalRef = null;  // the referrer and campaign belong to the landing page only
    const v = visible.current;
    v.since = document.visibilityState === "visible" ? Date.now() : 0;
    v.total = 0;
    const pause = () => { if (v.since) { v.total += Date.now() - v.since; v.since = 0; } };
    const report = () => {
      pause();
      if (v.total >= 1000) emit("page_engagement", { ms: Math.min(v.total, CAP_MS) });
      v.total = 0;
    };
    const onVis = () => {
      if (document.visibilityState === "visible") v.since = Date.now();
      else { report(); flushOnHide(); }
    };
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) { setNav(uid()); emit("page_view", { path }); v.since = Date.now(); } };
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("pageshow", onShow);
    window.addEventListener("pagehide", flushOnHide);
    return () => {
      report();
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("pageshow", onShow);
      window.removeEventListener("pagehide", flushOnHide);
    };
  }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

/** One search_completed per committed query/filter state whose results were shown. Reloading or returning to the
 *  same results reuses its search id (no new search), so later opens and copies stay attributed to it. */
export function SearchTracker({ results, ids, offset, qclass, category, tags, kind, sort, allLangs, page }: {
  results: number; ids: string[]; offset: number; qclass: string; category?: string; tags: string[]; kind?: string;
  sort?: string; allLangs: boolean; page: number;
}) {
  const params = useSearchParams();
  const key = `prthub:search:${params?.toString() ?? ""}`;
  useEffect(() => {
    if (optedOut()) return;
    // a bare listing with no query and no filter is browsing, not a search
    if (!["q", "category", "tag", "kind"].some((k) => params?.get(k))) { setSearch(null); return; }
    let id = "";
    try { id = sessionStorage.getItem(key) || ""; } catch { /* ignore */ }
    if (!id) {
      id = uid();
      try { sessionStorage.setItem(key, id); } catch { /* ignore */ }
      emit("search_completed", { results, qclass, category, tags, kind, sort, all_langs: allLangs, page }, { search: id });
    }
    setSearch({ id, ids, offset });
    const onClick = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.("a[data-content]") as HTMLAnchorElement | null;
      if (!a) return;
      const content = a.dataset.content!;
      const ctx = searchContext(content);
      if (!ctx.search) return;
      rememberOpen(content, ctx);
      emit("search_result_open", { content, position: ctx.position }, { search: ctx.search });
    };
    document.addEventListener("click", onClick, true);
    return () => { setSearch(null); document.removeEventListener("click", onClick, true); };
  }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
