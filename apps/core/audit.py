from .logging import redact_value
from .models import AuditLog


def client_ip(request):
    if request is None:
        return None
    return request.META.get("REMOTE_ADDR")


def audit(actor, action, target=None, result="ok", request=None, **detail):
    target_type = target_id = ""
    if target is not None:
        target_type = target.__class__.__name__.lower()
        target_id = str(getattr(target, "pk", ""))
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        result=result,
        detail={k: redact_value(v) for k, v in detail.items()},
        ip=client_ip(request),
    )
