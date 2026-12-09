"""A12: 18 locales, RTL, first-response HTML, canonical/hreflang, sitemaps, noindex, private no-store."""
import re

import pytest
from django.core.management import call_command

from apps.library import services as lib
from apps.library.models import Item
from prthub import launch


def test_launch_list_is_the_documented_18():
    assert launch.LOCALE_CODES == ["zh-hans", "zh-hant", "en", "ja", "ko", "de", "fr", "es", "pt", "it", "nl", "ru",
                                   "ar", "tr", "hi", "id", "vi", "th"]


def test_check_locales_command_passes():
    call_command("check_locales")


@pytest.mark.parametrize("code", launch.LOCALE_CODES)
def test_every_locale_renders_key_pages(seeded, as_user, code, alice):
    c = as_user()
    r = c.get(f"/{code}/")
    assert r.status_code == 200
    html = r.content.decode()
    assert f'lang="{launch.LOCALE_TAGS[code]}"' in html
    assert ('dir="rtl"' in html) == (code == "ar")
    for path in ("accounts/login/", "accounts/register/"):
        assert c.get(f"/{code}/{path}").status_code == 200
    ca = as_user(alice)
    for path in ("library/", "favorites/", "composer/", "clipboard/", "new/"):
        assert ca.get(f"/{code}/{path}").status_code == 200, path


def test_nav_is_translated(seeded, as_user):
    assert "我的资料库" in as_user().get("/zh-hans/").content.decode()
    assert "Meine Bibliothek" in as_user().get("/de/").content.decode()
    assert "مكتبتي" in as_user().get("/ar/").content.decode()


def test_detail_category_tag_pages_server_rendered(seeded, as_user):
    c = as_user()
    it = Item.objects.get(revisions__title="Isolated RS-485 interface review")
    r = c.get(f"/en/p/{it.pk}/")
    html = r.content.decode()
    assert "Isolated RS-485 interface review" in html and "Return a table" in html
    assert f'<link rel="canonical" href="http://localhost:8000/en/p/{it.pk}/"' in html or 'rel="canonical"' in html
    hreflangs = re.findall(r'hreflang="([^"]+)"', html)
    assert "en" in hreflangs and "zh-Hans" in hreflangs and "de" in hreflangs
    assert "fr" not in hreflangs                         # not ready => no alternate
    for url in ("/en/c/circuit-design/", "/en/t/rs-485/"):
        r = c.get(url)
        assert r.status_code == 200 and "RS-485" in r.content.decode() and "noindex" not in r.content.decode()
    assert f"/en/p/{it.pk}/".encode() in c.get("/en/c/electronics/").content   # ordinary crawlable links
    # arbitrary tag combos / search / sort variants are noindex
    assert b"noindex" in c.get("/en/", {"q": "rs485"}).content
    assert b"noindex" in c.get("/en/", {"tag": ["rs-485", "tolerance"]}).content
    assert b"noindex" in c.get("/en/", {"sort": "popular"}).content


def test_sitemaps_only_ready_public_urls(seeded, alice, as_user):
    draft = lib.create_item(alice, "prompt", "DRAFTONLY-TITLE", "private draft body text for the sitemap test",
                            language="en", run_ai=False)
    c = as_user()
    idx = c.get("/sitemap.xml").content.decode()
    assert idx.count("<sitemap>") == 18
    de = c.get("/sitemaps/de.xml").content.decode()
    it = Item.objects.get(revisions__title="Isolated RS-485 interface review")
    assert f"/de/p/{it.pk}" in de and draft.pk not in de
    fr = c.get("/sitemaps/fr.xml").content.decode()
    assert f"/fr/p/{it.pk}" not in fr
    from apps.publishing import services as pub
    pub.withdraw(it, it.owner)
    assert f"/de/p/{it.pk}" not in c.get("/sitemaps/de.xml").content.decode()


def test_private_responses_not_cacheable(seeded, alice, as_user):
    item = lib.create_item(alice, "prompt", "Mine", "private body with enough words for detection here", language="en", run_ai=False)
    ca = as_user(alice)
    for url in ("/en/library/", "/en/clipboard/", "/en/favorites/", "/en/composer/", f"/en/p/{item.pk}/"):
        cc = ca.get(url)["Cache-Control"]
        assert "no-store" in cc and "private" in cc, (url, cc)
    assert "no-store" in as_user().get("/en/accounts/login/")["Cache-Control"]
    pub_cc = as_user().get("/en/")["Cache-Control"]
    assert "public" not in pub_cc or "s-maxage" not in pub_cc


def test_share_entry_redirects_to_preferred_locale(seeded, as_user):
    it = Item.objects.get(revisions__title="Isolated RS-485 interface review")
    r = as_user().get(f"/p/{it.pk}")
    assert r.status_code in (301, 302) and f"/p/{it.pk}" in r["Location"]
    r = as_user().get(f"/de/p/{it.pk}/")
    assert r.status_code == 200 and "Prüfung der isolierten RS-485-Schnittstelle" in r.content.decode()


def test_every_msgid_translated_in_all_locales():
    from django.core.management import call_command
    from io import StringIO
    call_command("check_locales", "--min-overall", "100", stdout=StringIO())


@pytest.mark.parametrize("code", ["en", "de", "zh-hans"])
def test_listings_show_only_selected_language(seeded, as_user, code):
    c = as_user()
    for url in (f"/{code}/", f"/{code}/?q=prompt"):
        html = c.get(url).content.decode()
        # every card's rendition is in the selected language (no original-language fallback in listings)
        shown = set(re.findall(r'class="lang"[^>]*>([^<·]+)', html))
        assert all(launch.LOCALE_NAMES[code] in s for s in shown), (url, shown)


def test_language_select_autosubmits(seeded, as_user):
    html = as_user().get("/en/").content.decode()
    assert "data-autosubmit" in html and "logo-mark" in html
    assert "Prompts you can copy, save and combine." in html


def test_public_prompts_import_has_provenance_and_is_idempotent(db):
    from django.core.management import call_command
    from apps.library.models import SourceRecord
    call_command("seed_public_prompts")
    n = Item.objects.count()
    assert n >= 40
    src = SourceRecord.objects.filter(platform="awesome-chatgpt-prompts")
    assert src.count() == n and all(s.license == "cc0-1.0" and s.attribution for s in src)
    call_command("seed_public_prompts")
    assert Item.objects.count() == n


def test_variable_suggestion_template_renders_braces():
    from types import SimpleNamespace as NS
    from django.template.loader import render_to_string
    s = NS(pk=1, kind="variable", state="proposed", needs_review=False, value={"name": "audience", "description": "who"},
           span_start=0, span_end=0, passage="", result_item_id=None)
    html = render_to_string("library/_suggestions_panel.html", {"item": NS(pk="x"), "job": None, "sugg": [s], "names": {}})
    assert "{{audience}}" in html


def test_no_external_resource_references(seeded, as_user):
    """All frontend assets are served from this host: no CDN scripts, styles, fonts, images or @imports."""
    import pathlib
    ext = re.compile(r"""(?:src|href|action)=["']https?://|@import\s+(?:url\()?["']?https?://|url\(\s*["']?https?://""")
    for base in ("templates", "static/css", "static/js"):
        for f in pathlib.Path(base).rglob("*"):
            if f.suffix in (".html", ".css", ".js") and "vendor" not in f.parts:
                text = f.read_text(encoding="utf-8")
                assert not ext.search(text), f"external reference in {f}"
    c = as_user()
    for path in ("/en/", "/en/composer/", "/en/accounts/login/"):
        html = c.get(path).content.decode()
        for m in re.finditer(r'<(?:script|link|img)[^>]+(?:src|href)="(https?://[^"]+)"', html):
            assert m.group(1).startswith("http://localhost") or 'rel="canonical"' in m.group(0) or 'hreflang' in m.group(0), m.group(1)


def test_templates_use_no_plural_forms():
    """build_locales.py writes singular catalog entries only, so {% blocktranslate count %} / ngettext would fall
    back to English in every language. Phrase counts as 'Label: n' instead."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    offenders = [str(p) for p in (root / "templates").rglob("*.html") if "blocktranslate count" in p.read_text("utf-8")]
    offenders += [str(p) for p in (root / "apps").rglob("*.py") if "ngettext(" in p.read_text("utf-8")]
    assert not offenders, offenders
