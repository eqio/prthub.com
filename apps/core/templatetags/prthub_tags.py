import json

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag(takes_context=True)
def qs(context, **kwargs):
    """Return the current querystring with keys replaced (None/'' removes the key)."""
    request = context["request"]
    params = request.GET.copy()
    for k, v in kwargs.items():
        if v in (None, ""):
            params.pop(k, None)
        else:
            params[k] = v
    params.pop("_", None)
    s = params.urlencode()
    return f"?{s}" if s else "?"


@register.simple_tag(takes_context=True)
def qs_toggle_tag(context, tag_id):
    request = context["request"]
    params = request.GET.copy()
    tags = [t for t in params.getlist("tag") if t]
    if tag_id in tags:
        tags.remove(tag_id)
    else:
        tags.append(tag_id)
    params.setlist("tag", tags)
    params.pop("page", None)
    s = params.urlencode()
    return f"?{s}" if s else "?"


@register.filter
def highlight(text, query):
    """Escape text, then wrap case-insensitive occurrences of the query terms in <mark>."""
    text = text or ""
    if not query:
        return escape(text)
    import re
    terms = sorted({t for t in re.split(r"\s+", query.strip()) if t}, key=len, reverse=True)
    if not terms:
        return escape(text)
    pattern = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
    parts, last = [], 0
    for m in pattern.finditer(text):
        parts.append(escape(text[last:m.start()]))
        parts.append(f"<mark>{escape(m.group())}</mark>")
        last = m.end()
    parts.append(escape(text[last:]))
    return mark_safe("".join(parts))


@register.filter
def tojson(value):
    return mark_safe(json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def lang_label(code):
    from apps.core.i18n import lang_name
    return lang_name(code)


@register.simple_tag
def locale_url(name, locale, *args):
    from apps.core.utils import locale_reverse
    return locale_reverse(name, locale, *args)


@register.filter
def label(bound_field):
    """<label> for a form field without Django's trailing ':' suffix (cleaner in every language)."""
    return bound_field.label_tag(label_suffix="")
