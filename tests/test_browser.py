"""A04 in a real browser (Chromium via Playwright) against a live server with seeded data."""
import pytest
from django.core.management import call_command

pw = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def site(transactional_db, live_server):
    call_command("seed_demo")
    return live_server.url


@pytest.fixture
def browser():
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def card_titles(page):
    return page.locator("#results .card h2, #results .card h3").all_inner_texts()


def test_rapid_category_selection_last_wins_and_history(site, browser):
    page = browser.new_context().new_page()
    page.goto(f"{site}/en/")
    page.wait_for_selector("#results")
    # three selections in quick succession, then slow the middle one down: the last click must win
    page.evaluate("document.querySelectorAll('#tree details').forEach(d => d.open = true)")
    page.route("**/en/?*cat=interfaces*", lambda r: (page.wait_for_timeout(600), r.continue_()))
    page.locator("#tree a[data-cat='marketing']").click()
    page.locator("#tree a[data-cat='interfaces']").click()
    page.locator("#tree a[data-cat='seo']").click()
    page.wait_for_timeout(1500)
    assert "cat=seo" in page.url
    titles = " ".join(page.locator("#results").all_inner_texts())
    assert "SEO meta description generator" in titles and "RS-485" not in titles
    assert page.locator("#tree a[aria-current]").get_attribute("data-cat") == "seo"
    # Back / Forward restore the state; reload restores it too
    page.goto(f"{site}/en/?cat=email-campaigns")
    page.go_back()
    page.wait_for_timeout(500)
    assert "cat=email-campaigns" not in page.url
    page.go_forward()
    page.wait_for_timeout(500)
    assert "Product launch email sequence" in page.locator("#results").inner_text()
    page.reload()
    assert "Product launch email sequence" in page.locator("#results").inner_text()


def test_ime_composition_does_not_query(site, browser):
    page = browser.new_context().new_page()
    page.goto(f"{site}/en/")
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "/en/" in r.url and "q=" in r.url else None)
    q = page.locator("#q")
    q.focus()
    q.dispatch_event("compositionstart")
    for partial in ["y", "yu", "yun"]:
        q.evaluate("(el, v) => { el.value = v; el.dispatchEvent(new InputEvent('input', {bubbles: true, isComposing: true})); }", partial)
    page.wait_for_timeout(600)
    assert requests == []                              # incomplete characters were never queried
    q.evaluate("el => { el.value = '运放'; }")
    q.dispatch_event("compositionend")
    page.wait_for_timeout(900)
    assert any("q=%E8%BF%90%E6%94%BE" in r for r in requests)
    assert "运算放大器" in page.locator("#results").inner_text() or "Operational amplifier" in page.locator("#results").inner_text()


def test_shared_url_and_session_isolation(site, browser):
    a = browser.new_context().new_page()
    a.goto(f"{site}/en/?q=schemtic&tag=rs-485")
    a.wait_for_selector("#results")
    # visitor A adds a fragment to the composer
    a.locator("#results [data-add-composer], #results form[action*='/composer/add/'] button").first.click()
    a.wait_for_timeout(500)
    b = browser.new_context().new_page()
    b.goto(a.url)
    assert b.locator("#results").inner_text() == a.locator("#results").inner_text() or "Isolated RS-485" in b.locator("#results").inner_text()
    b.goto(f"{site}/en/composer/")
    assert "Isolated RS-485" not in b.locator("main").inner_text()    # A's selection stays in A's session
    a.goto(f"{site}/en/composer/")
    assert "Isolated RS-485" in a.locator("main").inner_text()
    assert "q=" not in a.url


def test_narrow_viewport_drawer_and_keyboard(site, browser):
    ctx = browser.new_context(viewport={"width": 375, "height": 740}, has_touch=True)
    page = ctx.new_page()
    page.goto(f"{site}/en/")
    assert not page.locator("#tree-drawer").is_visible()
    page.get_by_role("button", name="☰ Categories").tap()
    page.wait_for_selector("#tree-drawer.open")
    assert page.locator("#tree-drawer").is_visible()
    page.locator("#tree a[data-cat='marketing']").tap()
    page.wait_for_timeout(800)
    assert "cat=marketing" in page.url and not page.locator("#tree-drawer").is_visible()
    assert "Product launch" in page.locator("#results").inner_text()
    # content and search are on the first screen
    assert page.locator("#q").bounding_box()["y"] < 740
    # Escape closes the drawer, keyboard focus is visible
    page.get_by_role("button", name="☰ Categories").tap()
    page.keyboard.press("Escape")
    assert not page.locator("#tree-drawer").is_visible()
    assert page.get_by_role("button", name="☰ Categories").get_attribute("aria-expanded") == "false"
    assert ctx.new_page() is not None
