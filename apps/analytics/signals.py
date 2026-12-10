"""Log create/update/delete of user-facing records, attributed to the current session when there is one."""
from django.apps import apps
from django.db.models.signals import post_delete, post_save
from django.utils import timezone

from .context import current
from .models import EventLog, VisitSession

LOGGED_APPS = {"accounts", "library", "favorites", "composer", "clipboard", "publishing", "taxonomy", "jobs"}
SKIP_MODELS = {"jobs.jobattempt"}


def _source():
    ctx = current.get()
    return ctx[0] if ctx else None


def _write(kind, instance):
    meta = instance._meta
    label = f"{meta.app_label}.{meta.model_name}"
    if meta.app_label not in LOGGED_APPS or label in SKIP_MODELS:
        return
    sid = _source()
    data = {}
    for f in ("state", "kind", "language", "locale"):
        v = getattr(instance, f, None)
        if isinstance(v, str) and v:
            data[f] = v[:40]
    uid = None
    for f in ("owner_id", "user_id", "author_id", "created_by_id"):
        v = getattr(instance, f, None)
        if isinstance(v, int):
            uid = v
            break
    if label == "accounts.user":
        uid = instance.pk
    now = timezone.now()
    sess = VisitSession.objects.filter(pk=sid).values("visitor_id", "traffic").first() if sid else None
    EventLog.objects.create(session_id=sid, user_id=uid, at=now, received_at=now, kind=kind, model=label,
                            object_id=str(instance.pk)[:64], source="web" if sid else "worker", data=data,
                            visitor_id=sess["visitor_id"] if sess else "", traffic=sess["traffic"] if sess else "human")
    if sid:
        from django.db.models import F
        VisitSession.objects.filter(pk=sid).update(event_count=F("event_count") + 1)


def on_save(sender, instance, created, raw=False, **kw):
    if raw:
        return
    try:
        _write("record.create" if created else "record.update", instance)
    except Exception:
        import logging
        logging.getLogger("prthub.analytics").exception("record log failed")


def on_delete(sender, instance, **kw):
    try:
        _write("record.delete", instance)
    except Exception:
        import logging
        logging.getLogger("prthub.analytics").exception("record log failed")


for model in apps.get_models():
    if model._meta.app_label in LOGGED_APPS:
        post_save.connect(on_save, sender=model, dispatch_uid=f"analytics-save-{model._meta.label}")
        post_delete.connect(on_delete, sender=model, dispatch_uid=f"analytics-del-{model._meta.label}")


def on_login(sender, request, user, **kw):
    from .services import server_event
    if request is not None:
        server_event("signin_completed", request, user=user)


from django.contrib.auth.signals import user_logged_in  # noqa: E402

user_logged_in.connect(on_login, dispatch_uid="analytics-signin")
