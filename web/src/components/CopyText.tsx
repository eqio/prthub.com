"use client";
import { CopyButton } from "./CopyButton";
export function CopyText({ text, id }: { text: string; id: string }) {
  return <CopyButton text={() => text} variant="secondary" event={{ kind: "copy", id }} />;
}
