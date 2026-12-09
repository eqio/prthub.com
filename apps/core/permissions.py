"""Role helpers. Object-level checks live next to each model's service layer."""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def is_operator(user):
    return bool(user and user.is_authenticated and user.is_active and
                (user.is_superuser or getattr(user, "role", "") in ("operator", "admin")))


def is_site_admin(user):
    return bool(user and user.is_authenticated and user.is_active and
                (user.is_superuser or getattr(user, "role", "") == "admin"))


def _require(check):
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not check(request.user):
                from .audit import audit
                audit(request.user, "access.denied", result="denied", request=request, path=request.path)
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


operator_required = _require(is_operator)
admin_required = _require(is_site_admin)
