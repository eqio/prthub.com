from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path
from django.views.i18n import set_language

from apps.api.api import api
from apps.core import seo_views
from apps.jobs import views as job_views
from apps.library import views as library_views

urlpatterns = [
    path("p/<str:item_id>", library_views.share, name="share"),
    path("p/<str:item_id>/", library_views.share),
    path("robots.txt", seo_views.robots_txt),
    path("sitemap.xml", seo_views.sitemap_index),
    path("sitemaps/<str:locale>.xml", seo_views.sitemap_locale, name="sitemap_locale"),
    path("api/v1/", api.urls),
    path("i18n/setlang/", set_language, name="set_language"),
]

urlpatterns += i18n_patterns(
    path("", include("apps.library.urls")),
    path("", include("apps.library.editor_urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("favorites/", include("apps.favorites.urls")),
    path("composer/", include("apps.composer.urls")),
    path("clipboard/", include("apps.clipboard.urls")),
    path("jobs/<int:pk>/", job_views.status, name="job_status"),
    path("manage/", include("apps.manage.urls")),
    prefix_default_language=True,
)
