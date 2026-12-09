import difflib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.audit import audit
from apps.core.i18n import lang_name
from apps.core.middleware import mark_private
from apps.core.utils import fingerprint
from apps.jobs.dispatch import enqueue
from apps.jobs.models import JobRecord
from apps.publishing import services as pub
from apps.taxonomy.models import Category, Tag, TaskType

from . import importers, services
from .forms import ImportForm, ItemForm, PasteForm, TranslationEditForm
from .models import ImportRequest, Item, Revision, SourceConfig, SourceRecord, Suggestion, Translation


def _private(request, template, ctx):
    return mark_private(render(request, template, ctx))


@login_required
def new(request):
    mode = request.GET.get("mode", "write")
    form = (PasteForm if mode == "paste" else ItemForm)(request.POST or None,
                                                         initial={"kind": request.GET.get("kind", "prompt")})
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        primary, extra = form.categories()
        source = None
        lic, redist, attribution = cd["license"], cd["redistribution"], cd["attribution"]
        origin = "manual"
        if mode == "paste":
            origin = "paste"
            source = SourceRecord.objects.create(
                owner=request.user, platform=(cd.get("source_platform") or "manual")[:40], external_id="",
                canonical_url=cd.get("source_url") or "", author=cd.get("source_author") or "",
                acquisition="manual_paste", license=lic, redistribution=redist, attribution=attribution)
        item = services.create_item(
            request.user, cd["kind"], cd["title"] or cd["body"].strip().splitlines()[0][:120], cd["body"],
            language=cd["language"] or None, summary=cd["summary"], origin=origin, category=primary,
            extra_categories=extra, tags=form.tag_objects(), license=lic, redistribution=redist,
            attribution=attribution, source=source, variables=form.variable_list(),
            locked_passages=form.locked_list(), request=request)
        Item.objects.filter(pk=item.pk).update(allow_copies=cd["allow_copies"])
        messages.success(request, _("Saved privately. The original text is stored exactly as entered."))
        return redirect("editor:edit", item.pk)
    sources = SourceConfig.objects.filter(enabled=True)
    return _private(request, "library/new.html", {"form": form, "mode": mode, "import_form": ImportForm(),
                                                  "sources": sources})


@login_required
@require_POST
def import_url(request):
    form = ImportForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Enter a valid URL."))
        return redirect(reverse("editor:new") + "?mode=import")
    platform, external_id = importers.match_url(form.cleaned_data["url"])
    if platform is None:
        messages.error(request, _("This URL is not a supported source. Use “Paste from another platform” "
                                  "and record the source and licence."))
        return redirect(reverse("editor:new") + "?mode=paste")
    return _start_import(request, platform, external_id, form.cleaned_data["url"])


@login_required
@require_POST
def import_by_id(request):
    platform = request.POST.get("platform", "")
    external_id = request.POST.get("external_id", "")
    cfg = importers.config_for(platform)
    if cfg is None:
        raise Http404
    return _start_import(request, platform, external_id, f"{(cfg.api_base or '').rstrip('/')}/prompts/{external_id}")


def _start_import(request, platform, external_id, url):
    with transaction.atomic():
        req = ImportRequest.objects.create(owner=request.user, url=url, platform=platform, external_id=external_id)
        job, _ = enqueue("import", fingerprint("import", req.pk), owner=request.user,
                         payload={"import": req.pk})
        req.job = job
        req.save(update_fields=["job"])
    audit(request.user, "import.request", req, request=request, platform=platform, external_id=external_id)
    return redirect("editor:import_status", req.pk)


@login_required
def import_status(request, pk):
    req = get_object_or_404(ImportRequest, pk=pk, owner=request.user)
    tpl = "library/_import_status.html" if request.htmx else "library/import_status.html"
    return _private(request, tpl, {"req": req})


@login_required
def connector_search(request):
    platform = request.GET.get("platform", "prompts_chat")
    q = request.GET.get("q", "").strip()
    conn = importers.connector_for(platform)
    results, error = [], ""
    if conn and q:
        try:
            results = conn.search(q)
        except importers.FetchError as e:
            error = str(e)
        except Exception:
            error = _("The source could not be reached. Try again later.")
    return _private(request, "library/_connector_results.html",
                    {"results": results, "error": error, "platform": platform, "q": q})


@login_required
def edit(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    rev = item.current_revision
    initial = {
        "kind": item.kind if item.kind != "composition" else "prompt", "title": rev.title, "summary": rev.summary,
        "body": rev.body, "language": rev.language, "primary_category": item.primary_category_id,
        "extra_categories": [c.pk for c in item.categories.all() if c.pk != item.primary_category_id],
        "tags": [t.pk for t in item.tags.all()], "license": item.license, "redistribution": item.redistribution,
        "attribution": item.attribution, "allow_copies": item.allow_copies,
        "variables": "\n".join(f"{v.get('name')} | {v.get('description', '')}" for v in rev.variables),
        "locked": "\n---\n".join(rev.locked_passages),
    }
    form = ItemForm(request.POST or None, initial=initial)
    if item.kind == "composition":
        form.fields["kind"].choices = [("prompt", _("Composition"))]
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        with transaction.atomic():
            services.new_revision(item, request.user, title=cd["title"] or rev.title, summary=cd["summary"],
                                  body=cd["body"], language=cd["language"] or rev.language,
                                  variables=form.variable_list(), locked_passages=form.locked_list())
            primary, extra = form.categories()
            services.set_categories(item, primary, extra)
            services.set_tags(item, form.tag_objects())
            fields = {"license": cd["license"], "redistribution": cd["redistribution"],
                      "attribution": cd["attribution"], "allow_copies": cd["allow_copies"]}
            if item.kind != "composition":
                fields["kind"] = cd["kind"]
            Item.objects.filter(pk=item.pk).update(**fields)
        messages.success(request, _("Saved as a new private revision. Any published version is unchanged."))
        return redirect("editor:edit", item.pk)
    return _private(request, "library/edit.html", {
        "item": item, "rev": rev, "form": form, "lang_name": lang_name(rev.language),
        "translations": rev.translations.all().order_by("locale"),
        "jobs": JobRecord.objects.filter(revision=rev).order_by("-created_at")[:20],
        "published_differs": item.published_revision_id and item.published_revision_id != rev.pk})


@login_required
def suggestions(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    rev = item.current_revision
    sugg = list(rev.suggestions.all())
    names = {}
    from apps.taxonomy.services import names_map
    from django.utils import translation
    for kind, ids in (("category", [s.value.get("id") for s in sugg if s.kind == "category"]),
                      ("tag", [s.value.get("id") for s in sugg if s.kind == "tag"]),
                      ("task", [s.value.get("id") for s in sugg if s.kind == "task_type"])):
        names.update(names_map(kind, ids, translation.get_language()))
    job = JobRecord.objects.filter(revision=rev, kind="extract").order_by("-created_at").first()
    return _private(request, "library/_suggestions_panel.html",
                    {"item": item, "rev": rev, "sugg": sugg, "names": names, "job": job})


@login_required
@require_POST
def suggestion_action(request, item_id, sid):
    item = services.get_editable_item(request.user, item_id)
    s = get_object_or_404(Suggestion, pk=sid, revision__item=item)
    action = request.POST.get("action")
    rev = item.current_revision
    if action == "discard":
        s.state = Suggestion.DISCARDED
        s.save(update_fields=["state"])
    elif action in ("accept", "edit"):
        value = dict(s.value)
        edited = request.POST.get("value", None)
        if action == "edit" and edited is not None:
            key = {"title": "text", "summary": "text", "condition": "text", "language": "language"}.get(s.kind, "text")
            if s.kind == "fragment":
                key = "body"
            value[key] = edited
        with transaction.atomic():
            _apply_suggestion(request, item, rev, s, value)
            s.state = Suggestion.EDITED if action == "edit" else Suggestion.ACCEPTED
            s.value = value
            s.save(update_fields=["state", "value", "result_item"])
    audit(request.user, f"suggestion.{action}", item, request=request, kind=s.kind)
    return suggestions(request, item_id)


def _apply_suggestion(request, item, rev, s, value):
    user = request.user
    if s.kind in ("title", "summary"):
        services.new_revision(item, user, **{s.kind: value["text"]}, run_ai=False)
    elif s.kind == "language":
        services.new_revision(item, user, language=value["language"], run_ai=False)
    elif s.kind == "category":
        cat = Category.objects.filter(pk=value["id"]).first()
        if cat:
            if value.get("primary") or not item.primary_category_id:
                extras = [c for c in item.categories.all() if c.pk != cat.pk]
                services.set_categories(item, cat, extras)
            else:
                services.set_categories(item, item.primary_category, list(item.categories.all()) + [cat])
    elif s.kind == "tag":
        tag = Tag.objects.filter(pk=value["id"]).first()
        if tag:
            services.set_tags(item, list(item.tags.all()) + [tag])
    elif s.kind == "task_type":
        Item.objects.filter(pk=item.pk).update(task_type=TaskType.objects.filter(pk=value["id"]).first())
    elif s.kind == "fragment":
        body = value.get("body") or s.passage()
        frag = services.create_item(
            user, Item.FRAGMENT, value.get("title") or body[:80], body, language=rev.language, origin="manual",
            category=item.primary_category, tags=list(item.tags.all()), license=item.license,
            redistribution=item.redistribution, attribution=item.attribution,
            meta={"extracted_from": {"item": item.pk, "revision": rev.pk, "span": [s.span_start, s.span_end]}})
        s.result_item = frag
    elif s.kind == "variable":
        vars_ = [v for v in rev.variables if v.get("name") != value["name"]] + [
            {"name": value["name"], "description": value.get("description", "")}]
        services.new_revision(item, user, variables=vars_, run_ai=False)
    elif s.kind == "protected_term":
        terms = sorted(set(rev.protected_terms) | set(value.get("terms", [])))
        services.new_revision(item, user, protected_terms=terms, run_ai=False)
    elif s.kind == "condition":
        services.new_revision(item, user, conditions=list(dict.fromkeys(rev.conditions + [value["text"]])),
                              run_ai=False)
    elif s.kind in ("new_tag", "new_category"):
        s.needs_review = True  # routed to operators; nothing changes until they approve


@login_required
def publish(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    preview = pub.publish_preview(item, request.user)
    if request.method == "POST":
        try:
            pub.publish(item, request.user, request=request)
        except ValidationError:
            messages.error(request, _("This item cannot be published yet. Resolve the issues listed below."))
            return redirect("editor:publish", item.pk)
        if preview["moderation"]:
            messages.info(request, _("Submitted for review. It becomes public after an operator approves it."))
        else:
            messages.success(request, _("Published. Translations into all site languages have been queued."))
        return redirect("library:detail", item.pk)
    return _private(request, "library/publish.html", {"item": item, "p": preview})


@login_required
@require_POST
def withdraw(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    if request.POST.get("make_private"):
        pub.make_private(item, request.user, request=request)
        messages.success(request, _("The item is private again. Public links no longer show it."))
    else:
        pub.withdraw(item, request.user, request=request)
        messages.success(request, _("Publication withdrawn. Public access stopped immediately."))
    return redirect("editor:edit", item.pk)


@login_required
@require_POST
def trash(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    services.trash_item(request.user, item, request=request)
    messages.success(request, _("Moved to trash. You can restore it from My Library."))
    return redirect("library:mine")


@login_required
@require_POST
def restore(request, item_id):
    item = get_object_or_404(Item, pk=item_id, owner=request.user)
    services.restore_item(request.user, item, request=request)
    messages.success(request, _("Restored."))
    return redirect("editor:edit", item.pk)


@login_required
def revisions(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    revs = list(item.revisions.all().order_by("-number"))
    a = request.GET.get("a")
    b = request.GET.get("b")
    diff = None
    if a and b:
        ra = get_object_or_404(Revision, pk=a, item=item)
        rb = get_object_or_404(Revision, pk=b, item=item)
        diff = list(difflib.unified_diff(ra.body.splitlines(), rb.body.splitlines(), f"r{ra.number}",
                                         f"r{rb.number}", lineterm=""))
    return _private(request, "library/revisions.html", {"item": item, "revs": revs, "diff": diff, "a": a, "b": b})


@login_required
def translations(request, item_id):
    item = services.get_editable_item(request.user, item_id)
    rev_id = request.GET.get("rev")
    rev = item.revisions.filter(pk=rev_id).first() if rev_id else (item.published_revision or item.current_revision)
    rows = rev.translations.all().order_by("locale")
    return _private(request, "library/translations.html", {"item": item, "rev": rev, "rows": rows,
                                                           "lang_name": lang_name})


@login_required
def translation_edit(request, item_id, tr_id):
    """Authorized editor (owner, or operator via /manage/) corrects and locks a translation."""
    item = services.get_editable_item(request.user, item_id)
    tr = get_object_or_404(Translation, pk=tr_id, revision__item=item)
    return translation_edit_common(request, item, tr, redirect_to=("editor:translations", item.pk))


def translation_edit_common(request, item, tr, redirect_to):
    form = TranslationEditForm(request.POST or None, initial={"title": tr.title, "summary": tr.summary,
                                                              "body": tr.body, "lock": True})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            tr = Translation.objects.select_for_update().get(pk=tr.pk)
            tr.title, tr.summary, tr.body = (form.cleaned_data["title"], form.cleaned_data["summary"],
                                             form.cleaned_data["body"])
            tr.state = Translation.REVIEWED
            tr.locked = form.cleaned_data["lock"]
            tr.reviewed_by = request.user
            tr.reviewed_at = timezone.now()
            tr.needs_review = False
            tr.review_flags = []
            tr.save()
            JobRecord.objects.filter(revision=tr.revision, target_locale=tr.locale,
                                     state__in=[JobRecord.QUEUED]).update(state=JobRecord.CANCELLED,
                                                                          cancel_reason="human correction")
            from apps.search.indexer import reindex_item
            transaction.on_commit(lambda: reindex_item(item.pk))
        audit(request.user, "translation.review", tr, request=request, locale=tr.locale, locked=tr.locked)
        messages.success(request, _("Translation saved and marked human-reviewed."))
        return redirect(*redirect_to)
    return _private(request, "library/translation_edit.html", {"item": item, "tr": tr, "form": form,
                                                               "lang_name": lang_name})


@login_required
@require_POST
def translation_retry(request, item_id, tr_id):
    item = services.get_editable_item(request.user, item_id)
    tr = get_object_or_404(Translation, pk=tr_id, revision__item=item)
    retry_translation(tr)
    audit(request.user, "translation.retry", tr, request=request, locale=tr.locale)
    return redirect("editor:translations", item.pk)


def retry_translation(tr):
    from prthub import launch

    from apps.library.models import GlossaryState
    if tr.locked or tr.state == Translation.REVIEWED:
        return None
    gv = GlossaryState.current()
    job, _ = enqueue("translate", fingerprint("translate", tr.revision_id, tr.locale,
                                              launch.TRANSLATION_RULES_VERSION, gv),
                     revision=tr.revision, owner=tr.revision.item.owner, target_locale=tr.locale,
                     rules_version=launch.TRANSLATION_RULES_VERSION, payload={"mode": "single", "glossary_version": gv},
                     requeue_failed=True)
    Translation.objects.filter(pk=tr.pk).update(state=Translation.PENDING, job=job, error="")
    return job
