"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, type ReactNode, type RefCallback } from "react";
import type { ComposerState } from "@/lib/composer";

/** Runs a composer API call and adopts the returned state; resolves to null when it failed (a toast was shown). */
export type Act = (path: string, init?: RequestInit & { json?: unknown }) => Promise<ComposerState | null>;

// "Insert" from quick find puts text at the cursor of the fused draft when it is on screen, otherwise into the
// "Add your own text" box. Controlled textareas register their element and setter here.
type Target = { el: HTMLTextAreaElement | null; set: (v: string) => void };
type Registry = { register: (name: string, t: Target | null) => void; insert: (text: string) => boolean };
const Ctx = createContext<Registry>({ register: () => {}, insert: () => false });
const ORDER = ["fused", "own"];

export function InsertTargets({ children }: { children: ReactNode }) {
  const targets = useRef(new Map<string, Target>());
  const register = useCallback((name: string, t: Target | null) => {
    if (t) targets.current.set(name, t); else targets.current.delete(name);
  }, []);
  const insert = useCallback((text: string) => {
    for (const name of ORDER) {
      const t = targets.current.get(name);
      const el = t?.el;
      if (!t || !el || el.offsetParent === null) continue;  // not rendered or hidden tab
      const start = el.selectionStart ?? el.value.length, end = el.selectionEnd ?? start;
      const before = el.value.slice(0, start), after = el.value.slice(end);
      const sep = before && !before.endsWith("\n") ? "\n" : "";
      const next = `${before}${sep}${text}${after}`;
      t.set(next);
      requestAnimationFrame(() => { el.focus(); const pos = (before + sep + text).length; el.setSelectionRange(pos, pos); });
      return true;
    }
    return false;
  }, []);
  const value = useMemo(() => ({ register, insert }), [register, insert]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useInsert = () => useContext(Ctx).insert;

export function useInsertTarget(name: string, set: (v: string) => void): RefCallback<HTMLTextAreaElement> {
  const { register } = useContext(Ctx);
  const setRef = useRef(set);
  useEffect(() => { setRef.current = set; }, [set]);
  // Registration follows the element (attach/detach): an unmount cleanup would run after a replacement box with the
  // same name registered, and remove it.
  return useCallback((el: HTMLTextAreaElement | null) => {
    register(name, el ? { el, set: (v) => setRef.current(v) } : null);
  }, [name, register]);
}
