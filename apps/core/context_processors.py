from django.utils import translation

from prthub import launch

from .permissions import is_operator, is_site_admin


def prthub(request):
    lang = translation.get_language() or launch.DEFAULT_LOCALE
    user = getattr(request, "user", None)
    return {
        "LAUNCH_LOCALES": [(code, name) for _, code, name, _ in launch.LAUNCH_LOCALES],
        "LOCALE_TAGS": launch.LOCALE_TAGS,
        "CURRENT_LOCALE": lang,
        "CURRENT_LOCALE_TAG": launch.LOCALE_TAGS.get(lang, lang),
        "IS_RTL": lang in launch.RTL_LOCALES,
        "IS_OPERATOR": is_operator(user),
        "IS_SITE_ADMIN": is_site_admin(user),
    }
