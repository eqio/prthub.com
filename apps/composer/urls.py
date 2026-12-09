from django.urls import path

from . import views

app_name = "composer"
urlpatterns = [
    path("", views.composer, name="index"),
    path("add/<str:item_id>/", views.add, name="add"),
    path("text/", views.add_text, name="add_text"),
    path("part/<int:part_id>/remove/", views.remove, name="remove"),
    path("part/<int:part_id>/move/<str:direction>/", views.move, name="move"),
    path("part/<int:part_id>/verbatim/", views.verbatim, name="verbatim"),
    path("part/<int:part_id>/text/", views.edit_text, name="edit_text"),
    path("part/<int:part_id>/upgrade/", views.upgrade, name="upgrade"),
    path("reorder/", views.reorder, name="reorder"),
    path("settings/", views.settings_, name="settings"),
    path("fuse/", views.fuse, name="fuse"),
    path("run/<int:run_id>/", views.run_status, name="run_status"),
    path("accept/", views.accept, name="accept"),
    path("save/", views.save, name="save"),
    path("clear/", views.clear, name="clear"),
    path("open/<str:item_id>/", views.open_saved, name="open"),
]
