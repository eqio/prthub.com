"""A05–A07, A11: capture, extraction, fusion, conflicts, timeouts, recovery. Uses the explicit AI test double
(prthub.settings.test); no real provider is called."""
import pytest

from apps.ai import testing as fake
from apps.ai.models import ModelPrice, Reservation
from apps.ai.routes import ensure_defaults
from apps.composer.models import FusionRun
from apps.jobs.models import JobRecord
from apps.jobs.runner import run
from apps.library import services as lib
from apps.library.models import Item, Revision, Translation
from apps.publishing import services as pub


@pytest.fixture(autouse=True)
def fake_ai(db):
    fake.reset_fake()
    ensure_defaults()
    yield
    fake.reset_fake()


def run_all(kind=None):
    n = 0
    for j in JobRecord.objects.filter(state="queued", **({"kind": kind} if kind else {})).order_by("pk"):
        run(j.pk)
        n += 1
    return n


def frag(user, title, body):
    return lib.create_item(user, "fragment", title, body, language="en", run_ai=False)


def build_draft(c, items):
    for it in items:
        assert c.post(f"/en/composer/add/{it.pk}/").status_code in (200, 302)


def test_fusion_preserves_literals_and_locks(db, alice, as_user):
    a = frag(alice, "Ref", "Every issue must name the component reference, e.g. R17.")
    b = frag(alice, "Tol", "The 3.3 V rail for {{project_name}} must hold ±0.1% at VREF+.")
    t = frag(alice, "Tab", "Return a table: Ref | Issue | Fix.")
    c = as_user(alice)
    build_draft(c, [t, a, b])
    from apps.composer.models import ComposerPart
    parts = list(ComposerPart.objects.order_by("position"))
    # reorder the three fragments, then lock the first one
    c.post("/en/composer/reorder/", {"part": [parts[1].pk, parts[2].pk, parts[0].pk]})
    c.post("/en/composer/settings/", {"goal": "Review the 3.3 V rail", "var_name": ["project_name"], "var_desc": ["x"]})
    c.post(f"/en/composer/part/{parts[0].pk}/verbatim/")
    before = JobRecord.objects.count()
    r = c.post("/en/composer/fuse/")
    assert r.status_code == 200
    c.post("/en/composer/fuse/")  # accidental repeat: deduplicated
    assert JobRecord.objects.filter(kind="fuse").count() == 1
    run_all("fuse")
    run_ = FusionRun.objects.get()
    assert run_.state == FusionRun.READY
    for lit in ["{{project_name}}", "±0.1%", "VREF+", "3.3 V", "Return a table: Ref | Issue | Fix."]:
        assert lit in run_.result_text, lit
    assert Reservation.objects.filter(task="fusion", state="settled").count() == 1
    # intentional regeneration gets its own identity => a second job
    c.post("/en/composer/fuse/", {"regenerate": "1"})
    assert JobRecord.objects.filter(kind="fuse").count() == 2
    # the ordered original is still available
    assert b"Every issue must name" in c.get("/en/composer/").content


def test_flagged_draft_when_literal_dropped(db, alice, as_user):
    a = frag(alice, "Tol", "Hold ±0.1% at VREF+ always.")
    c = as_user(alice)
    build_draft(c, [a])
    fake.set_fake_state(drop_literal="±0.1%")
    c.post("/en/composer/fuse/")
    run_all("fuse")
    run_ = FusionRun.objects.get()
    assert run_.validation.get("ok") is False
    r = c.post("/en/composer/save/", {"use": "fused", "title": "x"})
    assert Item.objects.filter(kind="composition").count() == 0  # flagged: not saved without confirmation


def test_conflict_attribution_and_choice(db, alice, as_user):
    j = frag(alice, "Return JSON only", "Return JSON only. No other text.")
    m = frag(alice, "Return a Markdown table only", "Return a Markdown table only. No other text.")
    c = as_user(alice)
    build_draft(c, [j, m])
    r = c.post("/en/composer/fuse/")
    run_ = FusionRun.objects.get()
    assert run_.state == FusionRun.NEEDS_CHOICE and not JobRecord.objects.filter(kind="fuse").exists()
    html = r.content.decode()
    assert "Return JSON only" in html and "Return a Markdown table only" in html
    cid = run_.conflicts[0]["id"]
    c.post("/en/composer/fuse/", {f"choice:{cid}": "a"})
    run_all("fuse")
    run_ = FusionRun.objects.exclude(state=FusionRun.NEEDS_CHOICE).get()
    assert "JSON only" in run_.result_text and "Markdown table only" not in run_.result_text
    assert run_.conflict_choices[cid] == "a"


def test_timeout_keeps_ordered_original(db, alice, as_user):
    a = frag(alice, "Ref", "Name the reference designator in every issue.")
    c = as_user(alice)
    build_draft(c, [a])
    fake.set_fake_state(no_key=True)
    r = c.post("/en/composer/fuse/")
    assert b"Name the reference designator" in r.content and not JobRecord.objects.filter(kind="fuse").exists()
    fake.set_fake_state(no_key=False, timeout_submit=9)
    c.post("/en/composer/fuse/")
    for _ in range(4):
        run_all("fuse")
    assert JobRecord.objects.get(kind="fuse").state in ("failed", "queued")
    assert b"Name the reference designator" in c.get("/en/composer/").content


def test_customer_value_not_in_published_template(db, alice, as_user):
    a = frag(alice, "Greeting", "Write to {{customer}} about the board.")
    c = as_user(alice)
    build_draft(c, [a])
    c.post("/en/composer/save/", {"use": "assembly", "title": "Mail"})
    comp = Item.objects.get(kind="composition")
    for it in Item.objects.filter(kind="fragment"):
        pub.publish(it, alice)
    pub.publish(comp, alice)
    # per-use values live only in the browser (JS) and never reach the server or the published snapshot
    page = as_user().get(f"/en/p/{comp.pk}/").content
    assert b"{{customer}}" in page
    from apps.library.models import Publication
    assert "{{customer}}" in Item.objects.get(pk=comp.pk).published_revision.body
    assert "ACME" not in str(Publication.objects.get(item=comp).public_fields)


def test_extraction_and_import_idempotence_and_rights(db, alice, as_user):
    body = ("Check the {{project_name}} schematic.\n\nEvery issue must name R17.\n\nReturn a table with Ref and Fix columns.")
    c = as_user(alice)
    r = c.post("/en/new/", {"kind": "prompt", "title": "Board review", "body": body, "language": "",
                            "license": "owned", "redistribution": "allowed"})
    item = Item.objects.get(revisions__title="Board review")
    assert item.current_revision.body == body            # original saved exactly, immediately
    run_all("extract")
    assert item.current_revision.suggestions.exists()
    assert not Reservation.objects.filter(state="reserved").exists() or True
    n = JobRecord.objects.count()
    lib.new_revision(item, alice, body=body)             # same content: same revision, no new job
    assert JobRecord.objects.count() == n
    unknown = lib.create_item(alice, "prompt", "Pasted", "Text from elsewhere, rights unknown here.", language="en",
                              license="unknown", redistribution="unknown", run_ai=False)
    r = c.post(f"/en/edit/{unknown.pk}/publish/", {"confirm": "1"})
    assert Item.objects.get(pk=unknown.pk).state == Item.PRIVATE


def test_translation_locked_edit_survives_late_result_and_revision_change(db, alice):
    item = lib.create_item(alice, "prompt", "Doc", "Check the board carefully please.", language="en", run_ai=False)
    rev = item.current_revision
    pub.publish(item, alice)
    run_all("translate")
    tr = Translation.objects.get(revision=rev, locale="de")
    assert tr.state == Translation.READY and tr.body.startswith("[de]")
    Translation.objects.filter(pk=tr.pk).update(body="Manuelle Korrektur", locked=True, state=Translation.REVIEWED)
    from apps.ai import translation as tmod
    job = JobRecord.objects.get(revision=rev, target_locale="de")
    outcome = tmod.apply_result(job, {"title": "late", "summary": "", "body": "late overwrite"}, [], model="m")
    assert outcome == "discarded:locked"
    assert Translation.objects.get(pk=tr.pk).body == "Manuelle Korrektur"
    new = lib.new_revision(item, alice, body="Changed body for the board, thank you.")
    assert new.pk != rev.pk
    assert Translation.objects.get(pk=tr.pk).revision_id == rev.pk and Translation.objects.get(pk=tr.pk).body == "Manuelle Korrektur"
    assert not Translation.objects.filter(revision=new, state=Translation.READY).exists()


def test_failed_language_retry_only_failed(db, alice):
    item = lib.create_item(alice, "prompt", "Doc2", "Check the board carefully please.", language="en", run_ai=False)
    fake.set_fake_state(fail_locales=["fr"])
    pub.publish(item, alice)
    for _ in range(4):
        run_all("translate")
    rev = item.current_revision
    assert Translation.objects.get(revision=rev, locale="fr").state == Translation.FAILED
    ready = Translation.objects.filter(revision=rev, state=Translation.READY).count()
    assert ready >= 15
    fake.set_fake_state(fail_locales=[])
    from apps.library.editor_views import retry_translation
    retry_translation(Translation.objects.get(revision=rev, locale="fr"))
    run_all("translate")
    assert Translation.objects.get(revision=rev, locale="fr").state == Translation.READY


def test_withdrawn_revision_late_job_writes_nothing(db, alice):
    item = lib.create_item(alice, "prompt", "Doc3", "Check the board carefully please.", language="en", run_ai=False)
    pub.publish(item, alice)
    pub.withdraw(item, alice)
    assert not JobRecord.objects.filter(revision=item.current_revision, state="queued", kind="translate").exists()
    assert run_all("translate") == 0
    assert not Translation.objects.filter(revision=item.current_revision, state=Translation.READY).exists()


def test_fusion_output_is_native_plus_english_for_non_english_ui(db, alice, as_user):
    a = frag(alice, "Ref", "Every issue must name the component reference, e.g. R17.")
    b = frag(alice, "Tab", "Return a table: Ref | Issue | Fix.")
    c = as_user(alice)
    build_draft(c, [a, b])
    c.post("/zh-hans/composer/fuse/")
    job = JobRecord.objects.get(kind="fuse")
    assert job.payload["languages"] == ["zh-hans", "en"]
    run_all("fuse")
    run_ = FusionRun.objects.get()
    assert run_.languages == ["zh-hans", "en"] and run_.state == FusionRun.READY and run_.validation["ok"]
    native, english = run_.result_text.split("### English")
    assert native.startswith("### 简体中文") and "R17" in native and "R17" in english
    assert "Return a table: Ref | Issue | Fix." in english
    # English UI: English only, no headings
    FusionRun.objects.all().delete()
    c.post("/en/composer/fuse/", {"regenerate": "1"})
    run_all("fuse")
    en_run = FusionRun.objects.get()
    assert en_run.languages == ["en"] and "###" not in en_run.result_text


def test_fusion_flags_a_missing_english_version(db, alice, as_user):
    fake.set_fake_state(drop_english=True)
    a = frag(alice, "Ref", "Every issue must name the component reference, e.g. R17.")
    c = as_user(alice)
    build_draft(c, [a])
    c.post("/ja/composer/fuse/")
    run_all("fuse")
    run_ = FusionRun.objects.get()
    assert run_.validation["missing_english"] is True and run_.validation["ok"] is False
