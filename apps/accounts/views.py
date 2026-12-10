from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.encoding import force_bytes, force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.audit import audit
from apps.core.middleware import mark_private

from . import throttle
from .forms import LoginForm, PreferencesForm, RegisterForm
from .models import User


def _next_url(request):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return reverse("library:home")


def register(request):
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.authoring_language = translation.get_language() or "en"
        user.ui_locale = translation.get_language() or "en"
        user.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        audit(user, "account.register", user, request=request)
        from apps.analytics.services import server_event
        server_event("signup_completed", request, user=user)
        if user.email:
            _send_verification(request, user)
        messages.success(request, _("Welcome to PRTHub. Your account is ready."))
        return redirect(_next_url(request))
    return mark_private(render(request, "accounts/register.html", {"form": form, "next": _next_url(request)}))


def login_view(request):
    ip = request.META.get("REMOTE_ADDR")
    form = LoginForm(request, data=request.POST or None)
    locked = False
    if request.method == "POST":
        username = request.POST.get("username", "")
        if throttle.is_locked(username, ip):
            locked = True
            form.errors.clear()
            audit(None, "account.login_throttled", result="denied", request=request)
        elif form.is_valid():
            user = form.get_user()
            login(request, user)
            throttle.reset(username, ip)
            audit(user, "account.login", user, request=request)
            if user.ui_locale:
                translation.activate(user.ui_locale)
            return redirect(_next_url(request))
        else:
            throttle.record_failure(username, ip)
    return mark_private(render(request, "accounts/login.html",
                               {"form": form, "locked": locked, "next": _next_url(request)}))


@require_POST
def logout_view(request):
    logout(request)
    return redirect("library:home")


@login_required
def preferences(request):
    user = request.user
    form = PreferencesForm(request.POST or None, instance=user)
    if request.method == "POST" and form.is_valid():
        email_changed = "email" in form.changed_data
        user = form.save(commit=False)
        if email_changed:
            user.email_verified = False
        user.save()
        if email_changed and user.email:
            _send_verification(request, user)
            messages.info(request, _("We sent a verification link to your email address."))
        messages.success(request, _("Preferences saved."))
        translation.activate(user.ui_locale or "en")
        return redirect(reverse("accounts:preferences"))
    return mark_private(render(request, "accounts/preferences.html", {"form": form}))


def _send_verification(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    url = request.build_absolute_uri(reverse("accounts:verify_email", args=[uid, token]))
    send_mail(_("Verify your PRTHub email"), url, None, [user.email], fail_silently=True)


def verify_email(request, uidb64, token):
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (User.DoesNotExist, ValueError, TypeError):
        user = None
    if user and default_token_generator.check_token(user, token):
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        messages.success(request, _("Email verified. You can now use it for password recovery."))
    else:
        messages.error(request, _("This verification link is invalid or has expired."))
    return redirect("library:home")
