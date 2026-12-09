"""Rebuild locale/<lang>/LC_MESSAGES/django.po|mo from `manage.py makemessages` output + scripts/core_strings.tsv.

Usage: python manage.py makemessages -a-style extraction is replaced by this single step:
    python scripts/build_locales.py        # needs msgfmt (gettext)
Core strings are translated for all 18 locales; the remainder (admin-only wording, long help texts) falls back to
English until translated. `manage.py check_locales` reports both numbers.
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from prthub import launch  # noqa: E402

COLS = ["zh-hans", "zh-hant", "ja", "ko", "de", "fr", "es", "pt", "it", "nl", "ru", "ar", "tr", "hi", "id", "vi", "th"]


def to_locale(code):
    if code == "zh-hans":
        return "zh_Hans"
    if code == "zh-hant":
        return "zh_Hant"
    return code


def esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def read_msgids(po):
    ids, cur, mode = [], None, None
    for line in open(po, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("msgid_plural"):
            mode = "plural"
        elif line.startswith("msgid "):
            if cur is not None:
                ids.append(cur)
            cur = line[6:][1:-1]
            mode = "id"
        elif line.startswith("msgstr"):
            mode = "str"
        elif line.startswith('"') and mode == "id":
            cur += line[1:-1]
    if cur is not None:
        ids.append(cur)
    return [i.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\") for i in ids if i]


def main():
    base = os.path.join(ROOT, "locale")
    ids = read_msgids(os.path.join(base, "en", "LC_MESSAGES", "django.po"))
    table = {}
    for line in open(os.path.join(ROOT, "scripts", "core_strings.tsv"), encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        parts = line.rstrip("\n").split("|")
        assert len(parts) == 18, parts[0]
        table[parts[0]] = dict(zip(COLS, parts[1:]))
    import glob
    rest = [x.rstrip("\n") for x in open(os.path.join(ROOT, "scripts", "rest_ids.txt"), encoding="utf-8")]
    for f in sorted(glob.glob(os.path.join(ROOT, "scripts", "ui_*.tsv"))):
        for line in open(f, encoding="utf-8"):
            if not line.strip():
                continue
            parts = line.rstrip("\n").split("|")
            assert len(parts) == 18, (f, parts[0])
            parts = [p.replace("¦", "|") for p in parts]
            table.setdefault(rest[int(parts[0]) - 1], dict(zip(COLS, parts[1:])))
    for code in launch.LOCALE_CODES:
        if code == "en":
            continue
        d = os.path.join(base, to_locale(code), "LC_MESSAGES")
        os.makedirs(d, exist_ok=True)
        out = ['msgid ""', 'msgstr ""', '"Content-Type: text/plain; charset=UTF-8\\n"', f'"Language: {to_locale(code)}\\n"', ""]
        for i in ids:
            tr = table.get(i, {}).get(code, "")
            out += [f'msgid "{esc(i)}"', f'msgstr "{esc(tr)}"', ""]
        po = os.path.join(d, "django.po")
        open(po, "w", encoding="utf-8").write("\n".join(out))
        subprocess.run(["msgfmt", "-o", os.path.join(d, "django.mo"), po], check=True)
    print(f"{len(ids)} msgids; {len(table)} core strings; {len(launch.LOCALE_CODES) - 1} locales built")


if __name__ == "__main__":
    main()
