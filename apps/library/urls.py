from django.urls import path

from . import views

app_name = "library"
urlpatterns = [
    path("", views.home, name="home"),
    path("c/<str:cat_id>/", views.category_page, name="category"),
    path("t/<str:tag_id>/", views.tag_page, name="tag"),
    path("p/<str:item_id>/", views.detail, name="detail"),
    path("p/<str:item_id>/preview/", views.preview, name="preview"),
    path("p/<str:item_id>/raw/", views.raw, name="raw"),
    path("p/<str:item_id>/favorite/", views.favorite, name="favorite"),
    path("p/<str:item_id>/save-copy/", views.save_copy, name="save_copy"),
    path("p/<str:item_id>/report/", views.report, name="report"),
    path("suggest/", views.suggestions, name="suggest"),
    path("library/", views.my_library, name="mine"),
]
