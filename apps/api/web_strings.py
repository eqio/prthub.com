"""Interface strings used only by the Next.js web app (web/). Listed here so makemessages extracts them into the
gettext catalogs, which scripts/export_web_messages.py exports to web/messages/*.json."""
from django.utils.translation import gettext_noop as _

WEB_STRINGS = [
    _("Password"),
    _("Wrong username or password."),
    _("Something went wrong. Please try again."),
    # library filters, cards, home, add-with-values (2026-12-10)
    _("Add template to Composer"),
    _("Add with current values"),
    _("All languages"),
    _("Also show prompts not yet translated"),
    _("Browse all"),
    _("Clear all"),
    _("Filters"),
    _("Preview"),
    _("The template keeps its placeholders. Values you carry over stay on this device and fill the Composer preview."),
    _("Try one now"),
    _("Try:"),
    _("View other languages"),
    _("Favorites keep a link to the original template, so you always get its latest published version. Sort them into folders."),
    _("Sign in to use it on every device. You come back here afterwards."),
    # analytics opt-out (R13)
    _("Usage analytics is on in this browser."),
    _("Usage analytics is off in this browser."),
    _("Turn on"),
    _("Turn off"),
]
