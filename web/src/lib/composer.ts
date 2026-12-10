// Composer state as returned by /api/v1/composer (every composer call returns the whole state).
export type Part = {
  id: number; kind: "fragment" | "text"; keep_verbatim: boolean; text: string;
  title: string; item_id: string | null; revision: number | null; author: string;
};
export type Side = { part: string; label?: string; text: string; format?: string };
export type Conflict = { id: string; kind: string; description?: string; a: Side; b: Side };
export type RunState = "queued" | "running" | "needs_choice" | "ready" | "failed" | "cancelled";
export type Validation = {
  ok?: boolean; missing_literals?: string[]; missing_locks?: string[]; locks_intact?: boolean; missing_english?: boolean;
};
export type Run = {
  id: number; state: RunState; result_text: string; error: string; validation: Validation;
  conflicts: Conflict[]; conflict_choices: Record<string, string>; languages: string[];
};
export type DraftVar = { name: string; description?: string };
export type Draft = {
  id: number; title: string; goal: string; variables: DraftVar[]; favorite: boolean; share_url: string;
  item_id: string | null; fused_text: string; fused_ok: boolean; owned: boolean;
};
export type Upgrade = { part: number; title: string; from: number; to: number; diff: string };
export type Fuser = { id: number; title: string; favorite: boolean; parts: number };
export type ComposerState = {
  signed_in: boolean; ai_available: boolean; notice: string; draft: Draft | null; parts: Part[]; assembled: string;
  conflicts: Conflict[]; upgrades: Upgrade[]; run: Run | null; fusers: Fuser[];
};
export type FindResult = {
  items: { id: string; title: string; body: string; kind: string }[];
  clips: { id: number; title: string; body: string }[];
};

export const pending = (run: Run | null) => !!run && (run.state === "queued" || run.state === "running");
export const fusionShown = (run: Run | null) =>
  !!run && run.state !== "needs_choice" && run.state !== "failed" && run.state !== "cancelled";
