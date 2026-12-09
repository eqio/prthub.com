"""The Next.js app (web/) reuses the gettext catalogs: every t("...") msgid it uses must be translated in all
17 non-English exports, and the exports must match the compiled catalogs (re-run export_web_messages.py)."""
import gettext
import json
import pathlib
import re

from prthub import launch

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
T_CALL = re.compile(r'\bt\(\s*"((?:[^"\\]|\\.)*)"')


def _used():
    out = set()
    for f in (WEB / "src").rglob("*.ts*"):
        out |= {json.loads(f'"{m}"') for m in T_CALL.findall(f.read_text(encoding="utf-8"))}
    return out


def test_web_messages_exported_for_all_locales_and_in_sync():
    for code in launch.LOCALE_CODES:
        data = json.loads((WEB / "messages" / f"{code}.json").read_text(encoding="utf-8"))
        assert data["meta"]["code"] == code and data["meta"]["rtl"] == (code in launch.RTL_LOCALES)
        if code == "en":
            continue
        d = {"zh-hans": "zh_Hans", "zh-hant": "zh_Hant"}.get(code, code)
        with open(ROOT / "locale" / d / "LC_MESSAGES" / "django.mo", "rb") as fh:
            cat = {k: v for k, v in gettext.GNUTranslations(fh)._catalog.items() if isinstance(k, str) and k and v}
        assert data["messages"] == cat, f"{code}: web/messages out of date — run scripts/export_web_messages.py"


def test_every_web_string_is_translated():
    used = _used()
    assert len(used) > 40
    for code in launch.LOCALE_CODES:
        if code == "en":
            continue
        msgs = json.loads((WEB / "messages" / f"{code}.json").read_text(encoding="utf-8"))["messages"]
        missing = sorted(u for u in used if u not in msgs)
        assert not missing, f"{code} missing {missing[:5]}"


def test_web_source_has_no_external_asset_urls():
    pat = re.compile(r"""(?:src|href)=["'{`]https?://|url\(\s*["']?https?://|fonts\.googleapis|cdn\.jsdelivr|unpkg\.com""")
    for f in list((WEB / "src").rglob("*.ts*")) + list((WEB / "src").rglob("*.css")):
        assert not pat.search(f.read_text(encoding="utf-8")), f
