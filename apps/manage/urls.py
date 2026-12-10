from django.urls import path

from . import analytics_views as av
from . import views as v

app_name = "manage"
urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("users/", v.users, name="users"),
    path("users/<int:pk>/", v.user_detail, name="user"),
    path("taxonomy/", v.taxonomy, name="taxonomy"),
    path("taxonomy/review/", v.review_taxonomy, name="review_taxonomy"),
    path("glossary/", v.glossary, name="glossary"),
    path("sources/", v.sources, name="sources"),
    path("moderation/", v.moderation, name="moderation"),
    path("reports/", v.reports, name="reports"),
    path("content/", v.content, name="content"),
    path("content/bulk/", v.bulk, name="bulk"),
    path("translations/", v.translations_review, name="translations"),
    path("translations/<int:tr_id>/", v.translation_edit, name="translation_edit"),
    path("jobs/", v.jobs, name="jobs"),
    path("audit/", v.audit_log, name="audit"),
    path("analytics/", av.analytics, name="analytics"),
    path("analytics/<slug:section>/", av.analytics, name="analytics_section"),
    path("analytics/<slug:section>/export.csv", av.analytics_export, name="analytics_export"),
    path("sessions/", v.sessions, name="sessions"),
    path("sessions/export/", v.sessions_export, name="sessions_export"),
    path("sessions/<str:sid>/", v.session_detail, name="session"),
    path("export/", v.export, name="export"),
    path("import/", v.import_data, name="import"),
    path("ai/", v.ai_settings, name="ai"),
    path("ai/usage/", v.usage, name="usage"),
    path("ai/capacity/", v.capacity_view, name="capacity"),
    path("ai/reservations/<int:pk>/release/", v.release_reservation, name="release_reservation"),
]
