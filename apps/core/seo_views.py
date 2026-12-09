from xml.sax.saxutils import escape

from django.conf import settings
from django.http import Http404, HttpResponse
from django.utils import translation
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.library.models import Item, ItemCategory, ItemTag, Translation
from apps.taxonomy.models import Category, Tag
from prthub import launch


def ready_locales_by_item(items):
    """item_id -> set of launch locales whose text for the live published revision is ready."""
    out = {}
    rev_to_item = {}
    for it in items:
        rev = it.published_revision
        out[it.pk] = {rev.language} & set(launch.LOCALE_CODES)
        rev_to_item[rev.pk] = it.pk
    for rev_id, loc in Translation.objects.filter(revision_id__in=list(rev_to_item),
                                                  state__in=[Translation.READY, Translation.REVIEWED]) \
            .values_list("revision_id", "locale"):
        if loc in launch.LOCALE_CODES:
            out[rev_to_item[rev_id]].add(loc)
    return out


@require_GET
def robots_txt(request):
    lines = ["User-agent: *", "Disallow: /manage/", "Disallow: /*/library/", "Disallow: /*/composer/",
             "Disallow: /*/clipboard/", "Disallow: /*/favorites/", "Disallow: /*/accounts/", "Disallow: /*/new/",
             "Disallow: /*/edit/", f"Sitemap: {settings.SITE_URL}/sitemap.xml"]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


@require_GET
def sitemap_index(request):
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for code in launch.LOCALE_CODES:
        body.append(f"<sitemap><loc>{settings.SITE_URL}/sitemaps/{code}.xml</loc></sitemap>")
    body.append("</sitemapindex>")
    return HttpResponse("\n".join(body), content_type="application/xml")


@require_GET
def sitemap_locale(request, locale):
    if locale not in launch.LOCALE_CODES:
        raise Http404
    items = list(Item.objects.public().select_related("published_revision"))
    ready = ready_locales_by_item(items)
    urls = []
    with translation.override(locale):
        urls.append((reverse("library:home"), None, []))
        for it in items:
            locs = ready.get(it.pk, set())
            if locale not in locs:
                continue  # only eligible, ready language URLs
            alts = []
            for alt in sorted(locs):
                with translation.override(alt):
                    alts.append((launch.LOCALE_TAGS[alt], reverse("library:detail", args=[it.pk])))
            urls.append((reverse("library:detail", args=[it.pk]), it.published_at, alts))
        public_ids = [i.pk for i in items]
        cat_ids = set(ItemCategory.objects.filter(item_id__in=public_ids).values_list("category_id", flat=True))
        with_ancestors = set()
        for c in Category.objects.filter(pk__in=cat_ids):
            with_ancestors.update(p for p in c.path.strip("/").split("/") if p)
        for c in Category.objects.filter(pk__in=with_ancestors, is_active=True):
            urls.append((reverse("library:category", args=[c.pk]), None, []))
        tag_ids = set(ItemTag.objects.filter(item_id__in=public_ids).values_list("tag_id", flat=True))
        for t in Tag.objects.filter(pk__in=tag_ids, curated=True, is_active=True):
            urls.append((reverse("library:tag", args=[t.pk]), None, []))
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for path, lastmod, alts in urls:
        body.append("<url>")
        body.append(f"<loc>{escape(settings.SITE_URL + path)}</loc>")
        if lastmod:
            body.append(f"<lastmod>{lastmod.date().isoformat()}</lastmod>")
        for tag, href in alts:
            body.append(f'<xhtml:link rel="alternate" hreflang="{tag}" href="{escape(settings.SITE_URL + href)}"/>')
        body.append("</url>")
    body.append("</urlset>")
    return HttpResponse("\n".join(body), content_type="application/xml")
