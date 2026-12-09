"""Interface strings used only by the Next.js web app (web/). Listed here so makemessages extracts them into the
gettext catalogs, which scripts/export_web_messages.py exports to web/messages/*.json."""
from django.utils.translation import gettext_noop as _

WEB_STRINGS = [
    _("Password"),
    _("Wrong username or password."),
    _("Something went wrong. Please try again."),
]
