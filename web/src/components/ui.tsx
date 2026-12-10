import clsx from "clsx";
import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md" | "lg";
const variants: Record<Variant, string> = {
  primary: "bg-brand text-white hover:bg-brand-600 active:bg-brand-700 shadow-sm",
  secondary: "bg-surface text-ink border border-line hover:border-brand/40 hover:bg-brand-50",
  ghost: "text-ink-2 hover:bg-brand-50 hover:text-brand-700",
  danger: "bg-surface text-danger border border-red-200 hover:bg-red-50",
};
const sizes: Record<Size, string> = {
  sm: "h-8 px-3 text-[13px] gap-1.5 rounded-lg",
  md: "h-10 px-4 text-sm gap-2 rounded-[10px]",
  lg: "h-12 px-5 text-[15px] gap-2 rounded-xl",
};
export const buttonClass = (variant: Variant = "secondary", size: Size = "md", extra?: string) =>
  clsx("inline-flex select-none items-center justify-center whitespace-nowrap font-semibold transition-colors",
       "disabled:cursor-not-allowed disabled:opacity-50 [&_svg]:shrink-0", variants[variant], sizes[size], extra);

export function Button({ variant, size, className, ...p }: ComponentProps<"button"> & { variant?: Variant; size?: Size }) {
  return <button type="button" {...p} className={buttonClass(variant, size, className)} />;
}

export function ButtonLink({ variant, size, className, ...p }: ComponentProps<typeof Link> & { variant?: Variant; size?: Size }) {
  return <Link {...p} className={buttonClass(variant, size, className)} />;
}

export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: "neutral" | "brand" | "warn"; className?: string }) {
  const tones = { neutral: "bg-slate-100 text-ink-2", brand: "bg-brand-50 text-brand-700", warn: "bg-amber-50 text-amber-800" };
  return <span className={clsx("inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium", tones[tone], className)}>{children}</span>;
}

export function Card({ className, ...p }: ComponentProps<"div">) {
  return <div {...p} className={clsx("rounded-xl border border-line bg-surface shadow-card", className)} />;
}

export const inputClass =
  "h-10 w-full rounded-[10px] border border-slate-300 bg-surface px-3 text-[15px] text-ink placeholder:text-muted " +
  "focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/15";

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border border-dashed border-line bg-surface px-6 py-14 text-center text-muted">{children}</div>;
}
