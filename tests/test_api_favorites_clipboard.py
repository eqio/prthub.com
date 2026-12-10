"""Favorites folders and clipboard via the API: owner-only, CSRF on writes, byte-exact clipboard bodies."""
import json

from django.test import Client

from apps.clipboard.models import ClipEntry
from apps.favorites.models import Favorite, Folder
from apps.library import services as lib
from apps.library.models import Item


def session(user):
    c = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
    c.force_login(user)
    return c, c.get("/api/v1/meta").json()["csrf_token"]


def send(c, token, method, path, data=None):
    kw = {"HTTP_X_CSRFTOKEN": token}
    if data is not None:
        kw.update(data=json.dumps(data), content_type="application/json")
    return getattr(c, method)(f"/api/v1{path}", **kw)


def test_favorites_overview_folders_and_moves(seeded, alice, bob):
    items = list(Item.objects.public()[:3])
    c, tok = session(alice)
    for it in items:
        assert send(c, tok, "post", f"/items/{it.pk}/favorite").json()["favorite"]
    assert send(c, tok, "post", "/favorites/folders", {"name": "  "}).status_code == 400
    f = send(c, tok, "post", "/favorites/folders", {"name": "Hardware"}).json()
    ov = c.get("/api/v1/favorites/overview", {"locale": "en"}).json()
    assert ov["total"] == 3 and len(ov["items"]) == 3 and ov["folders"] == [{"id": f["id"], "name": "Hardware", "count": 0}]
    fav_id = ov["items"][0]["fav_id"]
    assert send(c, tok, "post", f"/favorites/{fav_id}/move", {"folder": f["id"]}).json()["folder"] == f["id"]
    inside = c.get("/api/v1/favorites/overview", {"locale": "en", "folder": f["id"]}).json()
    assert [i["fav_id"] for i in inside["items"]] == [fav_id] and inside["current"]["name"] == "Hardware"
    assert inside["folders"][0]["count"] == 1 and inside["items"][0]["folder_id"] == f["id"]
    assert send(c, tok, "patch", f"/favorites/folders/{f['id']}", {"name": "HW"}).json()["name"] == "HW"
    # another user can touch none of it
    b, btok = session(bob)
    assert b.get("/api/v1/favorites/overview", {"folder": f["id"]}).status_code == 404
    assert send(b, btok, "post", f"/favorites/{fav_id}/move", {"folder": None}).status_code == 404
    assert send(b, btok, "delete", f"/favorites/folders/{f['id']}").status_code == 404
    # deleting the folder keeps the favorite in the default list
    assert send(c, tok, "delete", f"/favorites/folders/{f['id']}").status_code == 200
    assert not Folder.objects.filter(pk=f["id"]).exists() and Favorite.objects.filter(pk=fav_id).exists()
    # a favorite that became private is counted, not shown
    hidden = items[1]
    Item.objects.filter(pk=hidden.pk).update(state="private")
    ov = c.get("/api/v1/favorites/overview", {"locale": "en"}).json()
    assert ov["unavailable"] == 1 and hidden.pk not in {i["id"] for i in ov["items"]}
    assert c.get("/api/v1/favorites/overview").status_code == 200
    assert Client().get("/api/v1/favorites/overview").status_code == 401


def test_clipboard_crud_pin_tags_and_convert(db, alice, bob):
    c, tok = session(alice)
    body = "col1\tcol2\r\n    indented\n\n"
    assert send(c, tok, "post", "/clipboard", {"body": "   "}).status_code == 400
    e = send(c, tok, "post", "/clipboard", {"body": body, "tags": ["sql", " sql ", ""]}).json()
    assert e["body"] == "col1\tcol2\n    indented\n\n" and e["tags"] == ["sql"]
    assert e["title"].startswith("col1")  # untitled entries take their first line
    other = send(c, tok, "post", "/clipboard", {"body": "other", "tags": ["misc"]}).json()
    assert [x["id"] for x in c.get("/api/v1/clipboard", {"tag": "sql"}).json()] == [e["id"]]
    assert send(c, tok, "post", f"/clipboard/{other['id']}/pin").json()["pinned"] is True
    assert c.get("/api/v1/clipboard").json()[0]["id"] == other["id"]  # pinned first
    up = send(c, tok, "put", f"/clipboard/{e['id']}", {"title": "Rows", "body": "a\tb\n", "tags": ["x"]}).json()
    assert up["title"] == "Rows" and up["body"] == "a\tb\n" and c.get(f"/api/v1/clipboard/{e['id']}").json()["tags"] == ["x"]
    conv = send(c, tok, "post", f"/clipboard/{e['id']}/convert?locale=zh-hans").json()
    item = Item.objects.get(pk=conv["item_id"])
    assert item.owner == alice and item.kind == "fragment" and item.state == "private"
    assert conv["edit_url"].startswith("/zh-hans/") and str(item.pk) in conv["edit_url"]
    assert ClipEntry.objects.get(pk=e["id"]).converted_item_id == item.pk
    b, btok = session(bob)
    for method, path, data in (("get", f"/clipboard/{e['id']}", None), ("put", f"/clipboard/{e['id']}", {"body": "x"}),
                               ("post", f"/clipboard/{e['id']}/pin", None), ("post", f"/clipboard/{e['id']}/convert", None),
                               ("delete", f"/clipboard/{e['id']}", None)):
        assert send(b, btok, method, path, data).status_code == 404, path
    assert b.get("/api/v1/clipboard").json() == []
    assert send(c, tok, "delete", f"/clipboard/{e['id']}").status_code == 200
    assert lib.can_view(alice, item)  # the converted fragment survives deleting the entry
