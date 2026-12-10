// Private, per-user data: favorites (with folders) and the clipboard. Shapes match /api/v1.
import type { Card } from "./api";

export type FavCard = Card & { fav_id: number; folder_id: number | null; author: string };
export type FavFolder = { id: number; name: string; count: number };
export type FavOverview = {
  folders: FavFolder[]; total: number; current: { id: number; name: string } | null; items: FavCard[]; unavailable: number;
};
export type Clip = {
  id: number; title: string; body: string; tags: string[]; pinned: boolean; updated_at: string; converted_item_id: string | null;
};

/** Where a signed-out visitor goes for a private page, coming back afterwards. */
export const loginUrl = (locale: string, next: string) => `/${locale}/login?next=${encodeURIComponent(next)}`;
