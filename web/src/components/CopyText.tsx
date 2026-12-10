"use client";
import { CopyButton } from "./CopyButton";
export function CopyText({ text, id, lang }: { text: string; id: string; lang?: string }) {
  return <CopyButton text={() => text} variant="secondary" ev={{ placement: "card", mode: "template", content: id, contentLocale: lang }} />;
}
