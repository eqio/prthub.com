"""Programmatic guards around AI output: protected literals, locked passages, modality, conflicts."""
import re
import unicodedata

PLACEHOLDER_RE = re.compile(r"\{\{\s*[A-Za-z_][\w.\-]*\s*\}\}|\$\{[A-Za-z_][\w:\-]*\}")
UNIT = r"(?:%|‰|ppm|[kMGmµu]?(?:V|A|W|Ω|Ohm|ohm|Hz|F|H|s|m|g)|dB[mV]?|°C|K|bit|bits|bps|Mbps|kbps)"
NUMBER_UNIT_RE = re.compile(rf"[±+\-−]?\d+(?:[.,]\d+)?\s?{UNIT}(?![A-Za-z])")
PLUSMINUS_RE = re.compile(r"±\s?\d+(?:[.,]\d+)?\s?%?")
IDENT_SIGN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9_]{1,15}[+\-−](?![A-Za-z0-9])")
IDENT_RE = re.compile(r"(?<![A-Za-z0-9\-])(?:[A-Z]{1,6}-?\d{1,6}[A-Z0-9]*|[A-Z]\d{1,4})(?![A-Za-z0-9])")
CODE_BLOCK_RE = re.compile(r"```.*?```", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
LOCK_TOKEN = "⟦LOCK {n}⟧"
LOCK_TOKEN_RE = re.compile(r"⟦LOCK (\d+)⟧")


def _norm(s):
    return unicodedata.normalize("NFKC", s).replace("\u2212", "−")


def protected_literals(text, extra=()):
    text = text or ""
    found = []
    for rx in (PLACEHOLDER_RE, PLUSMINUS_RE, NUMBER_UNIT_RE, IDENT_SIGN_RE, IDENT_RE, CODE_BLOCK_RE,
               INLINE_CODE_RE):
        for m in rx.finditer(text):
            lit = m.group().strip()
            if lit and lit not in found:
                found.append(lit)
    for e in extra:
        if e and e not in found:
            found.append(e)
    # drop literals fully contained in a longer literal (e.g. '3.3 V' inside a code block)
    return [lit for lit in found if not any(lit != o and lit in o and len(o) < 200 for o in found)] or found


def _present(lit, text):
    if lit in text:
        return True
    # a typographic minus and ASCII hyphen are the same polarity; '+' is never interchangeable
    alt = lit.replace("−", "-") if "−" in lit else lit.replace("-", "−")
    if alt != lit and alt in text:
        return True
    # tolerate whitespace differences between number and unit (3.3V vs 3.3 V)
    squeezed = re.sub(r"\s+", "", lit)
    return squeezed != lit and squeezed in re.sub(r"\s+", "", text)


def missing_literals(literals, draft):
    d = _norm(draft or "")
    return [lit for lit in literals if not _present(_norm(lit), d)]


def lock_passages(parts):
    """parts: list of (text, keep_verbatim). Returns (texts_for_model, locks)."""
    locks, out = [], []
    for text, verbatim in parts:
        if verbatim:
            token = LOCK_TOKEN.format(n=len(locks))
            locks.append(text)
            out.append(token)
        else:
            out.append(text)
    return out, locks


def reinsert_locks(draft, locks):
    used = set()

    def repl(m):
        n = int(m.group(1))
        if n < len(locks):
            used.add(n)
            return locks[n]
        return m.group()
    result = LOCK_TOKEN_RE.sub(repl, draft or "")
    missing = [i for i in range(len(locks)) if i not in used]
    return result, missing


def validate_draft(draft, literals, locks):
    """Report used to flag a draft before the author confirms it."""
    text, missing_locks = reinsert_locks(draft, locks)
    missing = missing_literals(literals, text)
    locks_intact = all(lock in text for lock in locks)
    return text, {"ok": not missing and not missing_locks and locks_intact, "missing_literals": missing,
                  "missing_locks": missing_locks, "locks_intact": locks_intact, "checked_literals": literals}


# --- requirement strength (translation review) -----------------------------------------
MODALS = {
    "must": {"en": ["must", "shall", "required", "always"], "zh-hans": ["必须", "务必", "应当", "一定"],
             "zh-hant": ["必須", "務必", "應當", "一定"], "ja": ["必ず", "しなければ", "必須", "なければならない"],
             "ko": ["반드시", "해야", "필수"], "de": ["muss", "müssen", "zwingend", "immer"],
             "fr": ["doit", "doivent", "obligatoire", "toujours"], "es": ["debe", "deben", "obligatorio", "siempre"],
             "pt": ["deve", "devem", "obrigatório", "sempre"], "it": ["deve", "devono", "obbligatorio", "sempre"],
             "nl": ["moet", "moeten", "verplicht", "altijd"], "ru": ["должен", "должна", "должны", "обязательно"],
             "ar": ["يجب", "لابد", "إلزامي"], "tr": ["mutlaka", "zorunlu", "gerekir", "-meli", "malı", "meli"],
             "hi": ["अवश्य", "चाहिए", "ज़रूरी", "जरूरी", "अनिवार्य"], "id": ["harus", "wajib", "selalu"],
             "vi": ["phải", "bắt buộc", "luôn"], "th": ["ต้อง", "จำเป็น", "เสมอ"]},
    "only_if": {"en": ["only if", "only when", "unless"], "zh-hans": ["仅当", "只有", "除非", "仅在"],
                "zh-hant": ["僅當", "只有", "除非", "僅在"], "ja": ["場合のみ", "限り", "のみ"],
                "ko": ["경우에만", "한해", "때만"], "de": ["nur wenn", "nur falls", "es sei denn"],
                "fr": ["seulement si", "uniquement si", "sauf si"], "es": ["solo si", "sólo si", "únicamente si", "salvo"],
                "pt": ["somente se", "apenas se", "a menos que"], "it": ["solo se", "soltanto se", "a meno che"],
                "nl": ["alleen als", "uitsluitend als", "tenzij"], "ru": ["только если", "только когда", "если только"],
                "ar": ["فقط إذا", "إلا إذا", "فقط عندما"], "tr": ["yalnızca", "sadece", "olmadıkça"],
                "hi": ["केवल तभी", "सिर्फ तभी", "केवल यदि", "जब तक"], "id": ["hanya jika", "kecuali"],
                "vi": ["chỉ khi", "trừ khi"], "th": ["เฉพาะเมื่อ", "ก็ต่อเมื่อ", "เว้นแต่"]},
    "optional": {"en": ["optional", "optionally", "may"], "zh-hans": ["可选", "可以", "可"], "zh-hant": ["可選", "可以", "可"],
                 "ja": ["任意", "オプション", "してもよい"], "ko": ["선택", "할 수 있"], "de": ["optional", "kann", "können"],
                 "fr": ["facultatif", "optionnel", "peut"], "es": ["opcional", "puede"], "pt": ["opcional", "pode"],
                 "it": ["facoltativo", "opzionale", "può"], "nl": ["optioneel", "mag", "kan"],
                 "ru": ["необязательно", "опционально", "может"], "ar": ["اختياري", "يمكن"],
                 "tr": ["isteğe bağlı", "opsiyonel", "olabilir"], "hi": ["वैकल्पिक", "सकते"],
                 "id": ["opsional", "boleh", "dapat"], "vi": ["tùy chọn", "có thể"], "th": ["ไม่บังคับ", "ได้", "อาจ"]},
}


def modality_counts(text, lang):
    t = (text or "").casefold()
    out = {}
    for kind, table in MODALS.items():
        words = table.get(lang) or table.get(lang.split("-")[0]) or []
        out[kind] = sum(t.count(w.casefold()) for w in words)
    return out


def modality_flags(src_text, src_lang, dst_text, dst_lang):
    """Flag when a requirement-strength marker in the source has no counterpart in the translation."""
    s, d = modality_counts(src_text, src_lang), modality_counts(dst_text, dst_lang)
    return [f"modality:{k}" for k in MODALS if s[k] > 0 and d[k] == 0]


# --- conflicts ---------------------------------------------------------------------------
FORMAT_PATTERNS = {
    "json": [r"\bjson\b"],
    "markdown_table": [r"markdown\s+table", r"markdown\s*表格", r"表格"],
    "yaml": [r"\byaml\b"],
    "csv": [r"\bcsv\b"],
    "plain_text": [r"plain\s+text", r"纯文本"],
}
EXCLUSIVE_RE = re.compile(r"\bonly\b|\bexclusively\b|\bnothing\s+else\b|仅|只|唯一", re.I)
FORMAT_VERB_RE = re.compile(r"\b(return|output|respond|reply|answer|format|produce)\b|输出|返回|回答", re.I)


def exclusive_formats(text):
    found = set()
    for sentence in re.split(r"(?<=[.!?。！？\n])", text or ""):
        low = sentence.casefold()
        if not EXCLUSIVE_RE.search(low) or not FORMAT_VERB_RE.search(low):
            continue
        for fmt, pats in FORMAT_PATTERNS.items():
            if any(re.search(p, low) for p in pats):
                found.add((fmt, sentence.strip()))
    return found


def detect_conflicts(parts):
    """parts: [(part_key, label, text)]. Returns conflicts between mutually exclusive output formats."""
    claims = []
    for key, label, text in parts:
        for fmt, sentence in exclusive_formats(text):
            claims.append((key, label, fmt, sentence))
    conflicts = []
    for i, a in enumerate(claims):
        for b in claims[i + 1:]:
            if a[2] != b[2] and a[0] != b[0]:
                cid = f"format:{a[0]}:{b[0]}"
                if not any(c["id"] == cid for c in conflicts):
                    conflicts.append({"id": cid, "kind": "output_format",
                                      "a": {"part": a[0], "label": a[1], "format": a[2], "text": a[3]},
                                      "b": {"part": b[0], "label": b[1], "format": b[2], "text": b[3]}})
    return conflicts
