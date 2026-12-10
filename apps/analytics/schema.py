"""R13 measurement rules in one place: the event allowlist (schema v1), route normalization, coarse audience
dimensions and traffic classes. Everything that reaches the analytics tables passes through here, so forbidden
data (raw search text, query strings, full URLs or user agents, IPs, private ids, prompt or clipboard text) has
no way in."""
import re
from urllib.parse import urlsplit

from django.conf import settings

SCHEMA_VERSION = 1

# ---------- traffic classes ----------
HUMAN, BOT, STAFF, SYNTHETIC, INTERNAL = "human", "bot", "staff", "synthetic", "internal"
TRAFFIC = [HUMAN, BOT, STAFF, SYNTHETIC, INTERNAL]
BOT_RE = re.compile(r"bot|crawl|spider|slurp|bingpreview|headless|python-requests|curl|wget|httpclient|"
                    r"facebookexternalhit|embedly|preview|monitor|uptime|lighthouse|pagespeed|playwright|puppeteer", re.I)
SYNTHETIC_RE = re.compile(r"PRTHubSynthetic", re.I)


def traffic_class(request, user_agent):
    """Known crawlers, synthetic checks, internal networks and staff are reported apart from human traffic."""
    if request.headers.get("X-Prthub-Synthetic") == "1" or SYNTHETIC_RE.search(user_agent):
        return SYNTHETIC
    if BOT_RE.search(user_agent) or not user_agent:
        return BOT
    if _internal(request):
        return INTERNAL
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False) and user.is_staff:
        return STAFF
    return HUMAN


def _internal(request):
    nets = getattr(settings, "ANALYTICS_INTERNAL_NETS", [])
    if not nets:
        return False
    import ipaddress
    from .middleware import client_ip
    try:
        ip = ipaddress.ip_address(client_ip(request))
    except ValueError:
        return False
    return any(ip in ipaddress.ip_network(n, strict=False) for n in nets)  # the address itself is never stored


# ---------- coarse audience dimensions (the full user agent is never stored) ----------
def ua_families(ua):
    u = ua or ""
    device = ("bot" if BOT_RE.search(u) else "tablet" if re.search(r"iPad|Tablet|Nexus 7|Nexus 10", u)
              else "mobile" if re.search(r"Mobi|Android|iPhone|iPod", u) else "desktop" if u else "unknown")
    browser = next((name for pat, name in (
        (r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"SamsungBrowser", "Samsung Internet"), (r"MicroMessenger", "WeChat"),
        (r"Firefox/|FxiOS", "Firefox"), (r"Chrome/|CriOS", "Chrome"), (r"Safari/", "Safari")) if re.search(pat, u)), "other")
    os_ = next((name for pat, name in (
        (r"Windows", "Windows"), (r"iPhone|iPad|iPod", "iOS"), (r"Android", "Android"), (r"Mac OS X|Macintosh", "macOS"),
        (r"CrOS", "ChromeOS"), (r"Linux", "Linux")) if re.search(pat, u)), "other")
    return device, browser, os_


# ---------- acquisition ----------
SEARCH_ENGINES = ("google.", "bing.com", "baidu.com", "duckduckgo.com", "yandex.", "sogou.com", "so.com", "yahoo.",
                  "naver.com", "ecosia.org", "startpage.com", "seznam.cz")
SOCIAL = ("twitter.com", "x.com", "t.co", "facebook.com", "linkedin.com", "reddit.com", "weibo.com", "zhihu.com",
          "youtube.com", "news.ycombinator.com", "mastodon", "bilibili.com", "douyin.com", "xiaohongshu.com")
CHANNELS = ["direct", "organic_search", "referral", "social", "campaign", "internal", "other"]
TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")


def ref_domain(value):
    """Referrer → normalized host only ('www.' dropped); anything else is discarded."""
    if not value:
        return ""
    host = (urlsplit(value if "//" in value else f"//{value}").hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    return host if re.fullmatch(r"[a-z0-9.-]{1,120}", host or "") and "." in host else ""


def campaign_value(v):
    """Only allowlisted campaign codes are kept (setting ANALYTICS_CAMPAIGNS); others become 'other'."""
    v = (v or "").strip().lower()[:40]
    if not v:
        return ""
    allowed = set(getattr(settings, "ANALYTICS_CAMPAIGNS", []))
    return v if v in allowed else ("other" if TOKEN_RE.match(v) else "")


def channel_for(domain, campaign, own_host=""):
    own = (own_host or getattr(settings, "ANALYTICS_SITE_HOST", "prthub.com")).lower().removeprefix("www.")
    if campaign:
        return "campaign"
    if not domain:
        return "direct"
    if domain == own or domain.endswith("." + own):
        return "internal"
    if any(s in domain for s in SEARCH_ENGINES):
        return "organic_search"
    if any(s in domain for s in SOCIAL):
        return "social"
    return "referral"


# ---------- routes ----------
LOCALE_RE = r"(?:zh-hans|zh-hant|en|ja|ko|de|fr|es|pt|it|nl|ru|ar|tr|hi|id|vi|th)"
ROUTES = [  # (pattern on the path, route name, group holding a public content id or category)
    (re.compile(rf"^/({LOCALE_RE})/?$"), "/:locale/", None),
    (re.compile(rf"^/({LOCALE_RE})/search/?$"), "/:locale/search", None),
    (re.compile(rf"^/({LOCALE_RE})/p/([a-z0-9]+)(?:/raw)?/?$"), "/:locale/p/:id", "item"),
    (re.compile(rf"^/({LOCALE_RE})/c/([a-z0-9-]+)/?$"), "/:locale/c/:category", "category"),
    (re.compile(rf"^/({LOCALE_RE})/t/([a-z0-9-]+)/?$"), "/:locale/t/:tag", "tag"),
    (re.compile(rf"^/({LOCALE_RE})/composer/?$"), "/:locale/composer", None),
    (re.compile(rf"^/({LOCALE_RE})/composer/s/[^/]+/?$"), "/:locale/composer/s/:token", None),
    (re.compile(rf"^/({LOCALE_RE})/favorites/?$"), "/:locale/favorites", None),
    (re.compile(rf"^/({LOCALE_RE})/clipboard/?$"), "/:locale/clipboard", None),
    (re.compile(rf"^/({LOCALE_RE})/clipboard/new/?$"), "/:locale/clipboard/new", None),
    (re.compile(rf"^/({LOCALE_RE})/clipboard/\d+/?$"), "/:locale/clipboard/:id", None),
    (re.compile(rf"^/({LOCALE_RE})/edit/[a-z0-9]+/?$"), "/:locale/edit/:id", None),
    (re.compile(rf"^/({LOCALE_RE})/login/?$"), "/:locale/login", None),
]
ID_SEGMENT = re.compile(r"^(?:\d+|[0-9a-f]{16,}|[a-z0-9]{10}|[A-Za-z0-9_-]{20,})$")


def normalize_path(path):
    """Path → (route pattern, ui locale, public-candidate id kind, id). Query strings are never part of it; unknown
    paths have their id-like segments replaced by ':id' so no object id leaks into a route dimension."""
    path = (path or "/").split("?", 1)[0].split("#", 1)[0][:300]
    for rx, name, kind in ROUTES:
        m = rx.match(path)
        if m:
            return name, m.group(1), kind, (m.group(2) if kind else "")
    parts = [p for p in path.split("/") if p]
    loc = ""
    if parts and re.fullmatch(LOCALE_RE, parts[0]):
        loc, parts = parts[0], parts[1:]
        prefix = "/:locale"
    else:
        prefix = ""
    norm = [":id" if ID_SEGMENT.match(p) else (p if re.fullmatch(r"[a-z0-9_.-]{1,40}", p) else ":seg") for p in parts[:6]]
    return (prefix + "/" + "/".join(norm)) if norm else (prefix + "/" if prefix else "/"), loc, None, ""


def public_ids(ids):
    """The subset of ids that are public items — only those may appear as a content dimension."""
    ids = {i for i in ids if i and re.fullmatch(r"[a-z0-9]{4,32}", i)}
    if not ids:
        return set()
    from apps.library.models import Item
    return set(Item.objects.public().filter(pk__in=ids).values_list("pk", flat=True))


# ---------- request log query parameters ----------
# Only structural parameters with safe values; free text (q, title, body, …) is reduced to "present".
SAFE_PARAMS = {"locale": r"[a-z-]{2,7}", "category": r"[a-z0-9-]{1,64}", "tag": r"[a-z0-9,-]{1,200}",
               "kind": r"[a-z]{1,16}", "sort": r"[a-z]{1,16}", "page": r"\d{1,4}", "langs": r"[a-z]{1,8}",
               "folder": r"\d{1,9}", "lang": r"[a-z-]{2,7}", "scope": r"[a-z]{1,16}", "days": r"\d{1,4}"}
TEXT_PARAMS = {"q", "query", "search", "text", "title", "body", "name"}


def safe_query(get):
    out = {}
    for k in list(get.keys())[:20]:
        v = get.get(k, "")
        if k in TEXT_PARAMS:
            if v.strip():
                out[k] = "<text>"
        elif k in SAFE_PARAMS and re.fullmatch(SAFE_PARAMS[k], v or ""):
            out[k] = v
    return out


def query_class(q):
    """What kind of search this was, without keeping the text: identifier (RS-485, R17, VREF+), alias, or text."""
    q = (q or "").strip()
    if not q:
        return "none"
    if re.search(r"[A-Za-z]+[-_ ]?\d|\d+[A-Za-z]|[A-Za-z]{2,}[+\-]$", q) and len(q) <= 24:
        return "identifier"
    try:
        from apps.search.normalize import normalize_text
        from apps.taxonomy.models import Alias
        if Alias.objects.filter(normalized=normalize_text(q)).exists():
            return "alias"
    except Exception:  # classification must never break a search
        pass
    return "text"


# ---------- event allowlist (schema v1) ----------
def _enum(*vals):
    return ("enum", set(vals))


ID = ("id", None)          # validated as a public item id (dropped otherwise)
SLUG = ("re", re.compile(r"^[a-z0-9-]{1,64}$"))
LOC = ("re", re.compile(r"^[a-z]{2}(?:-[a-z]{2,4})?$"))
INT = ("int", None)
BOOL = ("bool", None)
PLACEMENT = _enum("card", "detail", "preview", "composer", "clipboard", "editor", "fused", "other")
MODE = _enum("template", "values", "plain", "composition", "ai_result", "entry")
ACTION = _enum("favorite", "save", "clipboard", "composer", "other")

EVENTS = {
    # navigation
    "page_view": {"path": ("path", None), "ref": ("domain", None), "utm_source": ("campaign", None),
                  "utm_medium": ("campaign", None), "utm_campaign": ("campaign", None)},
    "page_engagement": {"ms": INT},
    # search
    "search_completed": {"results": INT, "qclass": _enum("none", "identifier", "alias", "text"), "category": SLUG,
                         "tags": ("slugs", None), "kind": SLUG, "sort": SLUG, "all_langs": BOOL, "page": INT},
    "search_result_open": {"content": ID, "position": INT},
    # copy
    "copy_attempt": {"placement": PLACEMENT, "mode": MODE, "content": ID, "position": INT, "content_locale": LOC,
                     "output_locale": LOC, "draft": INT},
    "copy_succeeded": {"placement": PLACEMENT, "mode": MODE, "content": ID, "position": INT, "content_locale": LOC,
                       "output_locale": LOC, "draft": INT},
    "copy_failed": {"placement": PLACEMENT, "mode": MODE, "content": ID, "position": INT, "draft": INT},
    # composer (client, after the server confirmed); `draft` is the composer draft (pseudonymous, never a dimension)
    "composer_item_added": {"content": ID, "placement": PLACEMENT, "position": INT, "content_locale": LOC,
                            "with_values": BOOL, "draft": INT},
    "composer_insert": {"placement": PLACEMENT, "draft": INT},
    # sign-in flows
    "signin_prompt": {"action": ACTION},
    "flow_completed": {"action": ACTION},
    # server-side (on commit)
    "favorite_added": {"content": ID}, "favorite_removed": {"content": ID},
    "composer_text_added": {"draft": INT}, "composer_item_removed": {"draft": INT},
    "composer_reordered": {"draft": INT}, "composer_saved": {"draft": INT, "parts": INT},
    "clipboard_action": {"action": _enum("create", "update", "pin", "unpin", "delete", "convert", "copy", "insert")},
    "signup_completed": {}, "signin_completed": {},
    "ai_task": {"task": SLUG, "outcome": SLUG, "duration_ms": INT, "job": INT},
    "language_switch": {"to": LOC},
}
CLIENT_EVENTS = {"page_view", "page_engagement", "search_completed", "search_result_open", "copy_attempt",
                 "copy_succeeded", "copy_failed", "composer_item_added", "composer_insert", "signin_prompt",
                 "flow_completed", "clipboard_action", "language_switch"}
CLIENT_ONLY_CLIPBOARD = {"copy", "insert"}  # other clipboard actions are recorded by the server


def clean_props(name, props):
    """Keep only allowlisted fields with valid values. Returns (props, content candidate id)."""
    spec = EVENTS.get(name, {})
    out, content = {}, ""
    for k, (kind, arg) in spec.items():
        v = (props or {}).get(k)
        if v is None or v == "":
            continue
        if kind == "enum" and isinstance(v, str) and v in arg:
            out[k] = v
        elif kind == "re" and isinstance(v, str) and arg.match(v):
            out[k] = v
        elif kind == "int" and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 10**9:
            out[k] = int(v)
        elif kind == "bool" and isinstance(v, bool):
            out[k] = v
        elif kind == "slugs" and isinstance(v, list):
            out[k] = [x for x in v[:5] if isinstance(x, str) and SLUG[1].match(x)]
        elif kind == "id" and isinstance(v, str):
            content = v[:32]
        elif kind == "domain" and isinstance(v, str):
            d = ref_domain(v)
            if d:
                out[k] = d
        elif kind == "campaign" and isinstance(v, str):
            c = campaign_value(v)
            if c:
                out[k] = c
        elif kind == "path" and isinstance(v, str):
            out[k] = v[:300]  # normalized by the caller, never stored as is
    return out, content
