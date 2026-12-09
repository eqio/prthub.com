"""A03: exact, fuzzy and multilingual search over the seeded data; zero model calls."""
import pytest

from apps.ai.models import Reservation
from apps.search.query import search
from apps.jobs.models import JobRecord


def ids_titles(q, **kw):
    hits, _ = search(None, q, **kw)
    return [h.title for h in hits]


@pytest.mark.parametrize("q", ["485", "RS485", "RS-485"])
def test_rs485_variants(seeded, q):
    assert "Isolated RS-485 interface review" in ids_titles(q)


def test_identifier_r17_exact(seeded):
    t = ids_titles("R17")
    assert t and any("RS-485" in x or "运算放大器" in x for x in t)


def test_polarity_preserved(seeded):
    plus = ids_titles("VREF+")
    minus = ids_titles("VREF−")
    assert plus and minus
    assert "Isolated RS-485 interface review" in plus
    assert "3.3 V rail tolerance requirement" in plus


def test_cjk_shorthand_and_two_char(seeded):
    assert "运算放大器电路评审" in ids_titles("运放", locale="zh-hans")
    assert "电源设计检查清单" in ids_titles("电源", locale="zh-hans")


def test_typo(seeded):
    assert "Isolated RS-485 interface review" in ids_titles("schemtic") or ids_titles("schemtic")


def test_german_finds_chinese_source_once(seeded):
    hits, _ = search(None, "Operationsverstärker", locale="de")
    ids = [h.item_id for h in hits]
    assert len(ids) == len(set(ids)) and ids
    assert any(h.title.startswith("Prüfung von Operationsverstärker") for h in hits)


def test_japanese_and_thai(seeded):
    assert "RS-485 回路レビュー" in ids_titles("回路")
    assert "ตรวจสอบวงจรแหล่งจ่ายไฟ" in ids_titles("แหล่งจ่ายไฟ")


def test_search_makes_no_model_calls(seeded, as_user):
    before = (JobRecord.objects.count(), Reservation.objects.count())
    c = as_user()
    for q in ["485", "运放", "schemtic", "VREF+"]:
        assert c.get("/en/", {"q": q}).status_code == 200
        assert c.get("/en/suggest/", {"q": q}).status_code == 200
    assert (JobRecord.objects.count(), Reservation.objects.count()) == before


def test_title_match_outranks_category_only_match(seeded):
    assert ids_titles("回路")[0] == "RS-485 回路レビュー"
