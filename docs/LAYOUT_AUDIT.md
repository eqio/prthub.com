# Layout audit (Django pages, December 2026)

Measured with headless Chromium at 1280 px and 375 px in `zh-hans` with a signed-in user (`scratchpad/audit.py`:
horizontal overflow, distinct font sizes and control heights per page, full-page screenshots).

## Root causes of the "chaotic" look
| Finding (before) | Cause | Fix |
|---|---|---|
| 10–12 font sizes per page; control heights 24/32/34/40/43/45 px | three stacked CSS override layers | one design system in `static/css/prthub.css`: type scale 12–28, controls 32 / 40 (44 for the search bar) |
| Intro text touching panels, cards touching each other | no vertical rhythm | `.page-head` + `.lead`, sibling spacing rule, list gaps |
| Composer: quick find far from parts, outputs stacked, empty sidebar | single long column | two columns: build (find → ordered parts → goal) and a sticky result panel with Original / AI fusion tabs |
| Composer result panes half-width | inline `style=` dropped by the CSP | no inline styles anywhere (0 left); classes only |
| Composer overflowed 196 px on phones | grid column sized to the longest unbreakable title | `minmax(0,1fr)` + truncation |
| Pin / sparkle glyphs rendered as empty boxes | emoji used as icons | text badge `.pin`, inline SVG `.ico` |
| "3 results" in English in every language | plural msgids not built | "Results: n" phrasing + test forbidding plurals |
| Report form always open on detail pages; languages as bullet list | — | `details.disclosure`; language chips with status |
| Favorites: folder select + Move cluttering cards | — | actions left, folder move right-aligned; folder list in sidebar |
| Labels end with ":" | Django `label_tag` suffix | `|label` filter without suffix |

## After (zh-hans)
All 18 audited pages: overflow 0 at 1280 and 375. Fonts 4–7 distinct sizes, all from the scale. Control heights 32 / 40 / 44
(30 for icon buttons inside composer parts; 36–42 only from the mobile header and native multi-selects).

## Still open
- Editor (`/library/new`, `/edit`) remains one long form; native multi-select for categories (188 px) should become a
  searchable chip picker — planned with the web/ rebuild.
- My Library filter row uses native selects; fine functionally, visually plain.
