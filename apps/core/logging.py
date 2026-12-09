"""Redaction for log records, error strings and audit details."""
import logging
import re

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"pchat_[A-Za-z0-9_\-]{6,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)(api[_-]?key|authorization|password|secret)(\"?\s*[:=]\s*\"?)[^\s\",]+"),
]


def redact(text):
    if text is None:
        return text
    s = str(text)
    for pat in SECRET_PATTERNS:
        if pat.groups >= 2:
            s = pat.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", s)
        else:
            s = pat.sub("[REDACTED]", s)
    return s


def redact_value(v):
    if isinstance(v, str):
        return redact(v)
    if isinstance(v, dict):
        return {k: redact_value(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [redact_value(x) for x in v]
    return v


class RedactingFilter(logging.Filter):
    def filter(self, record):
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover
            return True
        record.msg = redact(msg)
        record.args = ()
        if record.exc_info and record.exc_info[1] is not None:
            # keep the traceback type but scrub its message text
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        return True
