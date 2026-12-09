"""Several fusers per user: list/switch/delete, favorite, share (public fragments only), quick find."""
import pytest

from apps.composer.models import ComposerDraft
from apps.library.models import Item


@pytest.fixture
def pub_items(seeded):
    return list(Item.objects.public().filter(kind="prompt")[:2])


def _add(c, item):
    return c.post(f"/en/composer/add/{item.pk}/")


def test_multiple_fusers_list_switch_delete(pub_items, alice, as_user):
    c = as_user(alice)
    _add(c, pub_items[0])
    first = ComposerDraft.objects.get(owner=alice)
    assert c.post("/en/composer/new/").status_code == 302
    _add(c, pub_items[1])
    assert ComposerDraft.objects.filter(owner=alice).count() == 2
    html = c.get("/en/composer/fusers/").content.decode()
    assert html.count('class="panel') >= 2
    c.post(f"/en/composer/switch/{first.pk}/")
    assert f'value="{first.pk}" selected' in c.get("/en/composer/").content.decode()
    c.post(f"/en/composer/delete/{first.pk}/")
    assert ComposerDraft.objects.filter(owner=alice).count() == 1


def test_cannot_touch_someone_elses_fuser(pub_items, alice, bob, as_user):
    ca = as_user(alice)
    _add(ca, pub_items[0])
    d = ComposerDraft.objects.get(owner=alice)
    cb = as_user(bob)
    for path in (f"/en/composer/switch/{d.pk}/", f"/en/composer/delete/{d.pk}/", f"/en/composer/favorite/{d.pk}/",
                 f"/en/composer/share/{d.pk}/"):
        assert cb.post(path).status_code == 404
    assert ComposerDraft.objects.filter(pk=d.pk).exists()


def test_favorite_sorts_first(pub_items, alice, as_user):
    c = as_user(alice)
    _add(c, pub_items[0]); first = ComposerDraft.objects.get(owner=alice)
    c.post("/en/composer/new/"); _add(c, pub_items[1])
    c.post(f"/en/composer/favorite/{first.pk}/")
    from apps.composer import services
    assert services.list_drafts(alice)[0].pk == first.pk and services.list_drafts(alice)[0].favorite


def test_share_public_only_and_clone(pub_items, alice, bob, as_user):
    from apps.library import services as lib
    ca = as_user(alice)
    _add(ca, pub_items[0])
    d = ComposerDraft.objects.get(owner=alice)
    assert ca.post(f"/en/composer/share/{d.pk}/", {"on": "1"}).status_code in (200, 302)
    d.refresh_from_db()
    assert d.share_token
    anon = as_user()
    r = anon.get(f"/en/composer/s/{d.share_token}/")
    assert r.status_code == 200 and "noindex" in r["X-Robots-Tag"]
    assert pub_items[0].published_revision.title in r.content.decode()
    cb = as_user(bob)
    assert cb.post(f"/en/composer/s/{d.share_token}/copy/").status_code == 302
    assert ComposerDraft.objects.filter(owner=bob).count() == 1
    old = d.share_token
    ca.post(f"/en/composer/share/{d.pk}/", {"on": "0"})
    assert anon.get(f"/en/composer/s/{old}/").status_code == 404
    d.refresh_from_db()
    assert d.share_token == ""
    # a private fragment blocks sharing
    priv = lib.create_item(alice, "fragment", "My secret", "private body text", language="en", run_ai=False)
    ca.post(f"/en/composer/add/{priv.pk}/")
    ca.post(f"/en/composer/share/{d.pk}/", {"on": "1"})
    d.refresh_from_db()
    assert d.share_token == ""


def test_quick_find_returns_library_and_clipboard_hits(pub_items, alice, as_user):
    from apps.clipboard.models import ClipEntry
    ClipEntry.objects.create(owner=alice, title="Sig block", body="Best regards, Alice Wonderland")
    c = as_user(alice)
    word = pub_items[0].published_revision.title.split()[0]
    html = c.get("/en/composer/find/", {"q": word}).content.decode()
    assert pub_items[0].published_revision.title in html and "data-insert" in html
    assert "Wonderland" in c.get("/en/composer/find/", {"q": "wonderland"}).content.decode()
    assert "Nothing found" in c.get("/en/composer/find/", {"q": "zzzqqqxx"}).content.decode()
    assert c.get("/en/composer/find/").content.strip() == b""
