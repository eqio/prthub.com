"use client";
import { CopyButton } from "./CopyButton";
export function CopyText({ text }: { text: string }) {
  return <CopyButton text={() => text} variant="secondary" />;
}
