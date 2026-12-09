from django.urls import path

from . import editor_views as v

app_name = "editor"
urlpatterns = [
    path("new/", v.new, name="new"),
    path("import/url/", v.import_url, name="import_url"),
    path("import/id/", v.import_by_id, name="import_by_id"),
    path("import/search/", v.connector_search, name="connector_search"),
    path("import/<int:pk>/", v.import_status, name="import_status"),
    path("edit/<str:item_id>/", v.edit, name="edit"),
    path("edit/<str:item_id>/suggestions/", v.suggestions, name="suggestions"),
    path("edit/<str:item_id>/suggestions/<int:sid>/", v.suggestion_action, name="suggestion_action"),
    path("edit/<str:item_id>/publish/", v.publish, name="publish"),
    path("edit/<str:item_id>/withdraw/", v.withdraw, name="withdraw"),
    path("edit/<str:item_id>/trash/", v.trash, name="trash"),
    path("edit/<str:item_id>/restore/", v.restore, name="restore"),
    path("edit/<str:item_id>/revisions/", v.revisions, name="revisions"),
    path("edit/<str:item_id>/translations/", v.translations, name="translations"),
    path("edit/<str:item_id>/translations/<int:tr_id>/", v.translation_edit, name="translation_edit"),
    path("edit/<str:item_id>/translations/<int:tr_id>/retry/", v.translation_retry, name="translation_retry"),
]
