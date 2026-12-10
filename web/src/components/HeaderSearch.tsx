"use client";
import { usePathname } from "next/navigation";
import { SearchBox } from "./SearchBox";

/** Global search on interior pages; the home page has its own primary search box, so the header one hides there. */
export function HeaderSearch() {
  const path = usePathname() ?? "";
  if (/^\/[a-z-]+\/?$/.test(path)) return null;
  return <div className="hidden min-w-0 flex-1 justify-end xl:flex"><div className="w-full max-w-xs"><SearchBox /></div></div>;
}
