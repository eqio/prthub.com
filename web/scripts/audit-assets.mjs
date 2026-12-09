// The built app must not reference external origins for scripts, styles, fonts, images or frames.
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..");
const roots = [".next/static", ".next/server/app"].map((d) => join(WEB, d)).filter(existsSync);
const walk = (d) => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]));
const files = roots.flatMap(walk).filter((f) => /\.(js|css|html|rsc|body)$/.test(f));
const ALLOW = /^(https?:\/\/(www\.)?(prthub\.com|w3\.org|reactjs\.org|react\.dev|nextjs\.org|github\.com)|https?:\/\/(localhost|127\.0\.0\.1))/;
const pats = [/(?:src|href)\s*=\s*["'](https?:)?\/\/[^"']+/g, /url\(\s*["']?(https?:)?\/\/[^)"']+/g, /@import\s+["'](https?:)?\/\/[^"']+/g,
  /\bfonts\.(googleapis|gstatic)\.com/g, /\b(cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)/g];
const hits = [];
for (const f of files) {
  const s = readFileSync(f, "utf8");
  for (const p of pats) for (const m of s.matchAll(p)) {
    const url = m[0].replace(/^(src|href)\s*=\s*["']|^url\(\s*["']?|^@import\s+["']/, "");
    if (!ALLOW.test(url.startsWith("//") ? `https:${url}` : url)) hits.push(`${f}: ${m[0].slice(0, 120)}`);
  }
}
if (!files.length) { console.log("no build output found: run `npm run build` first"); process.exit(2); }
console.log(`scanned ${files.length} build files; external asset references: ${hits.length}`);
for (const h of hits.slice(0, 20)) console.log("  " + h);
process.exit(hits.length ? 1 : 0);
