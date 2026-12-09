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
    path("fusers/", views.drafts, name="drafts"),
    path("new/", views.new, name="new"),
    path("switch/", views.switch, name="switch"),
    path("switch/<int:draft_id>/", views.switch, name="switch_to"),
    path("delete/<int:draft_id>/", views.delete, name="delete"),
    path("favorite/<int:draft_id>/", views.favorite, name="favorite"),
    path("share/<int:draft_id>/", views.share, name="share"),
    path("s/<str:token>/", views.shared, name="shared"),
    path("s/<str:token>/copy/", views.shared_copy, name="shared_copy"),
    path("find/", views.find, name="find"),
    path("open/<str:item_id>/", views.open_saved, name="open"),
]
