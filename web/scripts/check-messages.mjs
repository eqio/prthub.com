// Every t("...") msgid used in src/ must exist in the gettext catalog, and be translated in every locale.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
process.chdir(join(dirname(fileURLToPath(import.meta.url)), ".."));

const walk = (d) => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]));
const used = new Set();
for (const f of walk("src").filter((f) => /\.tsx?$/.test(f))) {
  for (const m of readFileSync(f, "utf8").matchAll(/\bt\(\s*"((?:[^"\\]|\\.)*)"/g)) used.add(JSON.parse(`"${m[1]}"`));
}
let bad = 0;
for (const loc of readdirSync("messages").filter((f) => f.endsWith(".json"))) {
  if (loc === "en.json") continue;
  const cat = JSON.parse(readFileSync(join("messages", loc), "utf8")).messages;
  const missing = [...used].filter((k) => !cat[k]);
  if (missing.length) { bad++; console.log(`${loc}: missing ${missing.length}:`, missing.slice(0, 8)); }
}
console.log(`${used.size} msgids used in web/src; ${bad ? "FAIL" : "all translated in 17 locales"}`);
process.exit(bad ? 1 : 0);
