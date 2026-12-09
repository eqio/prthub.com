"""Browser smoke test for the web app: en / ar (RTL) / zh-hans at 1280 and 375 px.
Checks status, dir, horizontal overflow, console errors and any request to another origin; then fills a variable
and copies, opens search suggestions, and switches language.
Usage: .venv/bin/python web/scripts/smoke.py <screenshot dir> <item id with a {{variable}}> [base url]"""
import sys
from playwright.sync_api import sync_playwright
OUT, ID = sys.argv[1], sys.argv[2]
BASE = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:3100"
pages = [("home", "/{l}"), ("search", "/{l}/search?q=review"), ("detail", "/{l}/p/" + ID)]
problems = []
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in ((1280, 900), (375, 800)):
        ctx = b.new_context(viewport={"width": w, "height": h}, permissions=["clipboard-read", "clipboard-write"])
        for loc in ("en", "ar", "zh-hans"):
            for name, path in pages:
                pg = ctx.new_page()
                errs, ext = [], []
                pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.on("request", lambda r: not r.url.startswith(BASE) and not r.url.startswith("data:") and ext.append(r.url))
                r = pg.goto(BASE + path.format(l=loc), wait_until="load"); pg.wait_for_timeout(700)
                overflow = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                pg.screenshot(path=f"{OUT}/{name}-{loc}-{w}.png", full_page=False)
                d = pg.evaluate("document.documentElement.dir")
                print(f"{name:7} {loc:8} {w:5} status={r.status} dir={d} overflow={overflow} errors={len(errs)} external={len(ext)}")
                if overflow > 0: problems.append(f"{name}/{loc}/{w}: horizontal overflow {overflow}px")
                for e in errs[:3]: problems.append(f"{name}/{loc}/{w}: {e[:200]}")
                for e in ext[:3]: problems.append(f"{name}/{loc}/{w}: EXTERNAL {e}")
                pg.close()
        ctx.close()
    # interaction: fill a variable, copy, search suggestions
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    pg.goto(f"{BASE}/en/p/{ID}", wait_until="load"); pg.wait_for_timeout(700)
    inputs = pg.locator("main section input")
    if inputs.count():
        inputs.first.fill("ACME-42")
        pg.get_by_role("button", name="Copy with values").click()
        clip = pg.evaluate("navigator.clipboard.readText()")
        print("variable fill -> copied contains value:", "ACME-42" in clip)
    else:
        pg.get_by_role("button", name="Copy").first.click()
        print("copied chars:", len(pg.evaluate("navigator.clipboard.readText()")))
    pg.get_by_role("button", name="Add to Composer").click()
    pg.get_by_role("status").get_by_text("Added to Composer").wait_for(timeout=5000)
    print("add to composer: ok")
    raw = pg.get_by_role("link", name="Plain text").get_attribute("href")
    print("plain text link:", pg.request.get(BASE + raw).status, raw)
    pg.goto(f"{BASE}/en", wait_until="load"); pg.wait_for_timeout(700)
    pg.keyboard.press("/")
    pg.keyboard.type("revi")
    pg.wait_for_timeout(900)
    print("suggestions:", pg.locator("[role=listbox] [role=option]").count())
    pg.keyboard.press("Escape")
    pg.goto(f"{BASE}/en/search?q=review", wait_until="load"); pg.wait_for_timeout(700)
    pg.select_option("select", "de")
    pg.wait_for_url("**/de/search**")
    print("language switch ->", pg.url.replace(BASE, ""))
    b.close()
print("PROBLEMS:", len(problems))
for x in problems[:20]:
    print(" ", x)
sys.exit(1 if problems else 0)
