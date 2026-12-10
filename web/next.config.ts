import type { NextConfig } from "next";

// API_ORIGIN is read at build time (rewrites are compiled into the route manifest).
// Django serves the API, the operator console and its own static files. In production nginx routes these paths
// to Django directly; the rewrites make `next dev` / `next start` work standalone too.
const API_ORIGIN = process.env.API_ORIGIN ?? "http://127.0.0.1:8001";

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Django URLs end in "/"; never strip it, or Django and Next bounce redirects between each other.
  skipTrailingSlashRedirect: true,
  images: { unoptimized: true },
  async rewrites() {
    // ":path*" drops a trailing slash, so each pass-through has a slash-preserving twin listed first.
    const pass = (prefix: string) => [
      ...(prefix ? [{ source: `${prefix}/`, destination: `${API_ORIGIN}${prefix}/` }] : []),
      { source: `${prefix}/:path+/`, destination: `${API_ORIGIN}${prefix}/:path+/` },
      { source: `${prefix}/:path*`, destination: `${API_ORIGIN}${prefix}/:path*` },
    ];
    // Only the sub-paths below a prefix (the prefix page itself is a Next page).
    const below = (prefix: string) => [
      { source: `${prefix}/:path+/`, destination: `${API_ORIGIN}${prefix}/:path+/` },
      { source: `${prefix}/:path+`, destination: `${API_ORIGIN}${prefix}/:path+` },
    ];
    return {
      beforeFiles: [
        ...pass("/api"), ...pass("/static"), ...pass("/sitemaps"), ...pass("/p"), ...pass("/i18n"),
        ...pass("/:locale/manage"),
        // Django endpoints under areas rebuilt here (HTMX panels and form posts from Django pages). Must match nginx:
        // only /<locale>/composer, /<locale>/favorites, /<locale>/clipboard[/new|/<id>] are Next pages.
        ...below("/:locale/composer"), ...below("/:locale/favorites"),
        { source: "/:locale/clipboard/:sub(panel|save)/", destination: `${API_ORIGIN}/:locale/clipboard/:sub/` },
        { source: "/:locale/clipboard/:id(\\d+)/:action(delete|pin|convert)/", destination: `${API_ORIGIN}/:locale/clipboard/:id/:action/` },
        { source: "/robots.txt", destination: `${API_ORIGIN}/robots.txt` },
        { source: "/sitemap.xml", destination: `${API_ORIGIN}/sitemap.xml` },
      ],
      afterFiles: [],
      // Pages not yet rebuilt here fall through to the Django site (strangler migration: one area at a time).
      fallback: pass(""),
    };
  },
};
export default config;
