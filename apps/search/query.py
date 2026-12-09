"""Search service. Zero model calls; access and publication are re-checked after candidate retrieval."""
import time
from dataclasses import dataclass

from django.db import connection, transaction

from apps.library.models import Item
from apps.taxonomy.models import Alias, Category

from .normalize import normalize_text, query_identifier_key, query_ngrams

SCOPES = ("public", "category", "favorites", "private", "clipboard")
CANDIDATE_LIMIT = 1000
FUZZY_THRESHOLD = 0.45


@dataclass
class Hit:
    item_id: str
    doc_id: int
    locale: str
    score: float
    title: str
    summary: str
    body: str
    is_public: bool


def expand_term(term):
    """Shorthand/alias expansion from the maintained short-term index."""
    norm = normalize_text(term)
    alts = [norm]
    for a in Alias.objects.filter(normalized=norm):
        if a.kind == "shorthand" and a.expansion:
            alts.append(normalize_text(a.expansion))
    return alts


def split_terms(q):
    q = normalize_text(q)
    return [t for t in q.split(" ") if t][:8]


def _like(alt):
    return "%" + alt.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _term_sql(alts):
    """SQL predicate + score for one query term; any alternative (shorthand expansion) may match.

    Tiers: exact title / technical identifier > category, tag and alias names > title prefix/substring
    > body substring and CJK/Thai n-grams > trigram fuzzy.  Signed identifiers (VREF+, VREF−) never
    match fuzzily, so polarity is preserved.
    """
    preds, pred_params, scores, score_params = [], [], [], []
    for alt in alts:
        like = _like(alt)
        prefix = _like(alt)[1:]
        ik = query_identifier_key(alt) or alt
        grams = query_ngrams(alt)
        signed = alt.endswith(("+", "-"))
        p = ["d.title_norm = %s", "d.identifiers @> ARRAY[%s]::varchar[]", "d.terms_norm LIKE %s",
             "d.title_norm LIKE %s", "d.text_norm LIKE %s"]
        pp = [alt, ik, like, like, like]
        sc = ["CASE WHEN d.title_norm = %s THEN 1000 ELSE 0 END",
              "CASE WHEN d.identifiers @> ARRAY[%s]::varchar[] THEN 900 ELSE 0 END",
              "CASE WHEN d.terms_norm LIKE %s THEN 400 ELSE 0 END",
              "CASE WHEN d.title_norm LIKE %s THEN 480 ELSE 0 END",
              "CASE WHEN d.title_norm LIKE %s THEN 420 ELSE 0 END",
              "CASE WHEN d.text_norm LIKE %s THEN 120 ELSE 0 END"]
        sp = [alt, ik, like, prefix, like, like]
        if grams:
            p.append("d.ngrams @> %s::varchar[]")
            pp.append(grams)
            sc.append("CASE WHEN d.ngrams @> %s::varchar[] THEN 150 ELSE 0 END")
            sp.append(grams)
        elif len(alt) >= 4 and not signed:
            p.append("%s <%% (d.title_norm || ' ' || d.text_norm)")
            pp.append(alt)
            sc.append("60 * word_similarity(%s, d.title_norm || ' ' || d.text_norm)")
            sp.append(alt)
        preds.append("(" + " OR ".join(p) + ")")
        pred_params += pp
        # an item whose own title also contains the term outranks one that only matches via its category/tag names
        scores.append("(GREATEST(" + ", ".join(f"({x})" for x in sc) + ") + CASE WHEN d.title_norm LIKE %s THEN 60 ELSE 0 END)")
        score_params += sp + [like]
    return ("(" + " OR ".join(preds) + ")", pred_params,
            "GREATEST(" + ", ".join(scores) + ")", score_params)


def _candidates(user, q, scope, category_ids, tag_ids, locale):
    where, wparams = [], []
    if scope in ("public", "category"):
        where.append("d.is_public")
    elif scope == "private":
        where.append("NOT d.is_public AND d.owner_id = %s")
        wparams.append(user.pk)
    elif scope == "favorites":
        where.append("d.item_id IN (SELECT item_id FROM favorites_favorite WHERE user_id = %s)")
        where.append("(d.is_public OR d.owner_id = %s)")
        wparams += [user.pk, user.pk]
    if category_ids:
        where.append("d.category_ids && %s::varchar[]")
        wparams.append(list(category_ids))
    if tag_ids:
        where.append("d.tag_ids @> %s::varchar[]")
        wparams.append(list(tag_ids))
    score_parts, score_params = [], []
    for term in split_terms(q):
        pred, pp, sc, sp = _term_sql(expand_term(term))
        where.append(pred)
        wparams += pp
        score_parts.append(sc)
        score_params += sp
    if not score_parts:
        return []
    score_sql = " + ".join(score_parts) + " + (CASE WHEN d.locale = %s THEN 30 WHEN d.is_original THEN 10 ELSE 0 END)"
    score_params.append(locale)
    sql = (f"SELECT d.id, d.item_id, d.locale, ({score_sql}) AS score, d.title, d.summary, d.body, d.is_public "
           f"FROM search_searchdoc d WHERE {' AND '.join(where)} ORDER BY score DESC, d.id LIMIT {CANDIDATE_LIMIT}")
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute("SET LOCAL pg_trgm.word_similarity_threshold = %s", [FUZZY_THRESHOLD])
        cur.execute(sql, score_params + wparams)
        rows = cur.fetchall()
    return [Hit(item_id=r[1], doc_id=r[0], locale=r[2], score=float(r[3]), title=r[4], summary=r[5], body=r[6],
                is_public=r[7]) for r in rows]


def search(user, q, scope="public", category_id=None, tag_ids=(), locale="en"):
    """Returns (ordered unique hits, elapsed_ms). Every hit passed the live access gate."""
    t0 = time.perf_counter()
    if scope in ("private", "favorites", "clipboard") and not (user and user.is_authenticated):
        return [], 0.0
    category_ids = None
    if category_id:
        cat = Category.objects.filter(pk=category_id).first()
        category_ids = cat.descendant_ids() if cat else ["__none__"]
    hits = _candidates(user, q, scope, category_ids, tag_ids, locale)
    best = {}
    for h in hits:  # dedupe by item id, keep the best-scoring language
        if h.item_id not in best or h.score > best[h.item_id].score:
            best[h.item_id] = h
    ids = list(best)
    if scope in ("public", "category"):
        allowed = set(Item.objects.public().filter(pk__in=ids).values_list("pk", flat=True))
    elif scope == "private":
        allowed = set(Item.objects.filter(pk__in=ids, owner=user, trashed_at__isnull=True)
                      .values_list("pk", flat=True))
    else:
        allowed = set(Item.objects.visible_to(user).filter(pk__in=ids).values_list("pk", flat=True))
    # a public doc for an item the user owns must still be live; a private doc only for its owner
    result = [h for h in sorted(best.values(), key=lambda h: (-h.score, h.item_id)) if h.item_id in allowed]
    return result, (time.perf_counter() - t0) * 1000


def search_clipboard(user, q):
    from apps.clipboard.models import ClipEntry
    qs = ClipEntry.objects.filter(owner=user)
    if not q:
        return list(qs)
    norm = normalize_text(q)
    out = []
    for c in qs:
        hay = normalize_text(f"{c.title}\n{c.body}\n{' '.join(c.tags)}")
        if all(t in hay for t in norm.split(" ")):
            out.append(c)
    if out:
        return out
    with connection.cursor() as cur:
        cur.execute("SELECT id FROM clipboard_clipentry WHERE owner_id = %s AND "
                    "(word_similarity(%s, lower(body)) > 0.45 OR word_similarity(%s, lower(title)) > 0.45)",
                    [user.pk, norm, norm])
        ids = [r[0] for r in cur.fetchall()]
    return list(qs.filter(pk__in=ids))


def suggest(user, q, scope="public", locale="en", limit=8):
    if len(normalize_text(q)) < 1:
        return []
    hits, _ = search(user, q, scope=scope if scope != "clipboard" else "private", locale=locale)
    return hits[:limit]
