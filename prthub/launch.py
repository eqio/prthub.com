"""Central launch configuration for PRTHub.

Everything an operator may want to change at launch lives here and nowhere else.
Values marked *operator-adjustable* are only the defaults written into the
``SiteSettings`` row on first migrate; afterwards the operator edits them in
/manage/settings/ and the database value wins.
"""

from decimal import Decimal

# --- Locales -------------------------------------------------------------------
# One list drives the interface, URL prefixes, publication targets, sitemaps and
# tests.  (BCP-47 tag, Django language code / URL prefix, endonym, rtl)
LAUNCH_LOCALES = [
    ("zh-Hans", "zh-hans", "简体中文", False),
    ("zh-Hant", "zh-hant", "繁體中文", False),
    ("en", "en", "English", False),
    ("ja", "ja", "日本語", False),
    ("ko", "ko", "한국어", False),
    ("de", "de", "Deutsch", False),
    ("fr", "fr", "Français", False),
    ("es", "es", "Español", False),
    ("pt", "pt", "Português", False),
    ("it", "it", "Italiano", False),
    ("nl", "nl", "Nederlands", False),
    ("ru", "ru", "Русский", False),
    ("ar", "ar", "العربية", True),
    ("tr", "tr", "Türkçe", False),
    ("hi", "hi", "हिन्दी", False),
    ("id", "id", "Bahasa Indonesia", False),
    ("vi", "vi", "Tiếng Việt", False),
    ("th", "th", "ไทย", False),
]
LOCALE_CODES = [code for _, code, _, _ in LAUNCH_LOCALES]          # django / URL codes
LOCALE_TAGS = {code: tag for tag, code, _, _ in LAUNCH_LOCALES}    # code -> BCP-47 tag
LOCALE_NAMES = {code: name for _, code, name, _ in LAUNCH_LOCALES}
RTL_LOCALES = {code for _, code, _, rtl in LAUNCH_LOCALES if rtl}
DEFAULT_LOCALE = "en"

# Content languages may be outside the launch list (e.g. Polish originals are kept).
EXTRA_CONTENT_LANGUAGES = {"pl": "Polski", "sv": "Svenska", "uk": "Українська", "fa": "فارسی",
                           "he": "עברית", "ms": "Bahasa Melayu", "cs": "Čeština", "el": "Ελληνικά"}

# --- AI model routes (operator-adjustable defaults) ------------------------------
# Each task routes independently; routes may share provider + model.
DEFAULT_PROVIDER = "openai"
DEFAULT_MODEL_ROUTES = {
    "extraction": {"provider": "openai", "model": "gpt-5-mini", "max_output_tokens": 2500},
    "classification": {"provider": "openai", "model": "gpt-5-mini", "max_output_tokens": 800},
    "fusion": {"provider": "openai", "model": "gpt-5-mini", "max_output_tokens": 3000},
    "translation": {"provider": "openai", "model": "gpt-5-mini", "max_output_tokens": 4000},
}
# Extraction and classification share one structured call when both route to the same model.
SHARE_EXTRACTION_CLASSIFICATION_CALL = True
# Indicative USD prices per 1M tokens; the operator must confirm them against the
# provider's current price list before enabling paid calls.
DEFAULT_MODEL_PRICES = {
    "gpt-5-mini": {"input": Decimal("0.25"), "output": Decimal("2.00"), "batch_discount": Decimal("0.50")},
}

# --- Budget, guests, publication (operator-adjustable defaults) -------------------
MONTHLY_AI_BUDGET_USD = Decimal("200.00")
RETRY_RESERVE_PCT = Decimal("0")          # optional reserve withheld from capacity estimates
GUEST_FUSION_ALLOWANCE_PER_SESSION = 1     # operator may set 0
GUEST_DAILY_SITE_QUOTA = 200               # fusions per UTC day across all guests
GUEST_RATE_LIMIT_PER_IP_PER_HOUR = 5
USER_DAILY_AI_JOBS_DEFAULT = 200
PUBLICATION_POLICY = "author_confirmed"    # or "pre_moderation"

# --- Network / jobs ---------------------------------------------------------------
PROVIDER_TIMEOUT_SECONDS = 60
PROVIDER_MAX_RETRIES = 3
IMPORT_MAX_BYTES = 2 * 1024 * 1024
IMPORT_TIMEOUT_SECONDS = 10
IMPORT_MAX_REDIRECTS = 3
IMPORT_RATE_PER_HOST_PER_MINUTE = 30
TRANSLATION_RULES_VERSION = "t1"
FUSION_RULES_VERSION = "f1"
EXTRACTION_RULES_VERSION = "e1"
BATCH_MIN_ITEMS = 8                        # below this, translations use the rate-limited worker path
