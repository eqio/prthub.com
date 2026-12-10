from django.test import Client


def test_analytics_pages_render(seeded, admin):
    c = Client(HTTP_USER_AGENT="Mozilla/5.0 Chrome/140.0")
    c.force_login(admin)
    for s in ("overview", "acquisition", "pages", "search", "funnels", "health"):
        for q in ("", "?range=today", "?range=90d&traffic=human&traffic=bot", "?range=custom&from=2025-01-01&to=2025-02-01"):
            r = c.get(f"/en/manage/analytics/{s}/{q}")
            assert r.status_code == 200, (s, q)
        r = c.get(f"/en/manage/analytics/{s}/export.csv?range=7d")
        assert r.status_code == 200 and b"# timezone" in b"".join(r.streaming_content)
    assert c.get("/en/manage/analytics/health/?recent=1").status_code == 200
