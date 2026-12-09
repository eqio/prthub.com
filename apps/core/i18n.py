from django.utils import translation

from prthub import launch

CONTENT_LANGS = set(launch.LOCALE_CODES) | set(launch.EXTRA_CONTENT_LANGUAGES)


def lang_name(code):
    return launch.LOCALE_NAMES.get(code) or launch.EXTRA_CONTENT_LANGUAGES.get(code) or code


def content_locale(request):
    """Content viewing/copying language: explicit ?lang= > user preference > interface locale."""
    lang = request.GET.get("lang", "")
    if lang in CONTENT_LANGS:
        return lang
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.content_language in CONTENT_LANGS:
        return user.content_language
    return translation.get_language() or launch.DEFAULT_LOCALE
