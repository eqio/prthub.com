from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.utils.translation import gettext_lazy as _

from prthub import launch

from .models import User, language_choices


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=False, label=_("Email (optional, for password recovery)"))

    class Meta:
        model = User
        fields = ("username", "email")


class LoginForm(AuthenticationForm):
    pass


class PreferencesForm(forms.ModelForm):
    ui_locale = forms.ChoiceField(label=_("Interface language"),
                                  choices=[(c, n) for _, c, n, _ in launch.LAUNCH_LOCALES])
    authoring_language = forms.ChoiceField(label=_("Preferred authoring language"), choices=language_choices)
    content_language = forms.ChoiceField(label=_("Content viewing and copying language"),
                                         choices=[("", _("Same as interface"))] + language_choices())
    email = forms.EmailField(required=False, label=_("Email (optional, for password recovery)"))

    class Meta:
        model = User
        fields = ("ui_locale", "authoring_language", "content_language", "email")
