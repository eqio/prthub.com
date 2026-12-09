"""Local text normalisation, identifier keys and CJK/Thai n-grams (no model calls)."""
import re
import unicodedata

MINUS_CHARS = {"−": "-", "‒": "-", "–": "-", "—": "-", "‐": "-", "‑": "-",
               "＋": "+", "﹢": "+", "－": "-"}
_MINUS_RE = re.compile("|".join(map(re.escape, MINUS_CHARS)))

# Han, Hiragana, Katakana, Hangul, Thai, Lao, Khmer, Myanmar — scripts without reliable spaces
NOSPACE_RE = re.compile(
    r"[぀-ヿ㐀-䶿一-鿿豈-﫿가-힯฀-๿຀-໿"
    r"ក-៿က-႟ㇰ-ㇿｦ-ﾟ]+"
)
IDENT_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{0,8}[0-9A-Za-z]*(?:[-_/.][0-9A-Za-z]+)*)([+\-]?)(?![A-Za-z0-9])")


def normalize_text(s):
    s = unicodedata.normalize("NFKC", s or "")
    s = _MINUS_RE.sub(lambda m: MINUS_CHARS[m.group()], s)
    return re.sub(r"\s+", " ", s).strip().casefold()


def _is_identifier(tok):
    if len(tok) < 2:
        return False
    has_digit = any(c.isdigit() for c in tok)
    has_alpha = any(c.isalpha() for c in tok)
    upper = tok.isupper() and len(tok) >= 2
    return has_digit or upper or (has_alpha and any(c in "-_/." for c in tok))


def identifier_keys(text):
    """Keys for the exact technical-identifier index.

    'RS-485' -> {'rs-485', 'rs485', '485'};  'VREF+' -> {'vref+'};  'VREF−' -> {'vref-'};  'R17' -> {'r17'}
    """
    text = unicodedata.normalize("NFKC", text or "")
    text = _MINUS_RE.sub(lambda m: MINUS_CHARS[m.group()], text)
    keys = set()
    for m in IDENT_RE.finditer(text):
        tok, sign = m.group(1), m.group(2)
        if not tok or not _is_identifier(tok if not sign else tok + "X"):
            continue
        if sign and not tok.isupper() and not any(c.isdigit() for c in tok):
            sign = ""  # ordinary hyphenated words are not polarity identifiers
        low = tok.casefold()
        if sign:
            keys.add(low + sign)
            continue
        keys.add(low)
        compact = re.sub(r"[-_/.]", "", low)
        keys.add(compact)
        for part in re.split(r"[-_/]", low):
            if part.isdigit() and len(part) >= 2:
                keys.add(part)
    return {k for k in keys if len(k) >= 2}


def query_identifier_key(q):
    q = normalize_text(q)
    if not q or " " in q:
        return None
    if q.endswith(("+", "-")) and len(q) > 1:
        return q
    return re.sub(r"[-_/.]", "", q) if any(c.isalnum() for c in q) else None


def ngrams(text):
    out = set()
    for run in NOSPACE_RE.findall(normalize_text(text)):
        out.update(run)
        out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def query_ngrams(q):
    grams = []
    for run in NOSPACE_RE.findall(normalize_text(q)):
        if len(run) == 1:
            grams.append(run)
        else:
            grams.extend(run[i:i + 2] for i in range(len(run) - 1))
    return grams


TRAD_ONLY = set("這個們們說時會來對發還與為從應過頁點體開關樣認實現電腦語機資據專業產區運動處")
SIMP_ONLY = set("这个们说时会来对发还与为从应过页点体开关样认实现电脑语机资据专业产区运动处")
LATIN_HINTS = {
    "de": {"und", "der", "die", "das", "nicht", "mit", "für", "ist", "eine", "jede"},
    "fr": {"le", "la", "les", "et", "des", "une", "pour", "avec", "est", "chaque"},
    "es": {"el", "la", "los", "las", "y", "para", "con", "una", "cada", "que"},
    "pt": {"o", "os", "e", "para", "com", "uma", "cada", "não", "que", "do"},
    "it": {"il", "lo", "gli", "e", "per", "con", "una", "ogni", "che", "non"},
    "nl": {"de", "het", "een", "en", "voor", "met", "niet", "elke", "van", "is"},
    "tr": {"ve", "bir", "için", "ile", "her", "bu", "olarak", "değil"},
    "id": {"dan", "yang", "untuk", "dengan", "setiap", "tidak", "ini", "adalah"},
    "vi": {"và", "của", "cho", "với", "mỗi", "không", "là", "các"},
    "pl": {"i", "w", "nie", "na", "się", "dla", "z", "każdy"},
    "en": {"the", "and", "for", "with", "each", "every", "must", "is", "of", "to"},
}


def detect_language(text):
    """Script + stop-word heuristic used before (or without) AI. Authors can correct it."""
    t = text or ""
    counts = {"kana": 0, "han": 0, "hangul": 0, "thai": 0, "arabic": 0, "deva": 0, "cyr": 0, "latin": 0}
    trad = simp = 0
    for ch in t:
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF:
            counts["kana"] += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            counts["han"] += 1
            trad += ch in TRAD_ONLY
            simp += ch in SIMP_ONLY
        elif 0xAC00 <= o <= 0xD7AF:
            counts["hangul"] += 1
        elif 0x0E00 <= o <= 0x0E7F:
            counts["thai"] += 1
        elif 0x0600 <= o <= 0x06FF:
            counts["arabic"] += 1
        elif 0x0900 <= o <= 0x097F:
            counts["deva"] += 1
        elif 0x0400 <= o <= 0x04FF:
            counts["cyr"] += 1
        elif ch.isalpha() and o < 0x0250:
            counts["latin"] += 1
    if counts["kana"] > 0 and counts["kana"] * 4 >= counts["han"] * 0.5:
        return "ja"
    top = max(counts, key=counts.get)
    if counts[top] == 0:
        return "en"
    if top == "han":
        return "zh-hant" if trad > simp else "zh-hans"
    mapping = {"hangul": "ko", "thai": "th", "arabic": "ar", "deva": "hi", "cyr": "ru", "kana": "ja"}
    if top in mapping:
        return mapping[top]
    words = re.findall(r"[a-zà-ÿğışçöüăâđêôơư]+", t.casefold())
    scores = {lang: sum(w in hints for w in words) for lang, hints in LATIN_HINTS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "en"
