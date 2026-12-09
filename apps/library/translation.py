"""Translation target rules (pure functions + scheduling)."""
from prthub import launch

from .models import Item, Translation


def available_locales(revision):
    """Original language + ready/human-reviewed translations of this exact revision."""
    langs = {revision.language}
    langs.update(revision.translations.filter(state__in=[Translation.READY, Translation.REVIEWED])
                 .values_list("locale", flat=True))
    return langs


def plan_targets(source_language, available, public, owner_pref):
    """Return the ordered list of missing target locales.

    private: distinct {owner's preferred language, English} minus what is available.
    public : all launch locales minus what is available (an in-list original counts as available;
             an out-of-list original is kept in addition to the 18).
    """
    available = set(available) | {source_language}
    if public:
        wanted = list(launch.LOCALE_CODES)
    else:
        wanted = []
        for loc in (owner_pref or "en", "en"):
            if loc not in wanted:
                wanted.append(loc)
    return [loc for loc in wanted if loc not in available]


def targets_for(revision, public=None):
    item = revision.item
    if public is None:
        public = item.state == Item.PUBLISHED and item.published_revision_id == revision.pk
    return plan_targets(revision.language, available_locales(revision), public, item.owner.authoring_language)
