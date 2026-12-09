from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import language_choices
from apps.taxonomy.models import Category, Tag

from .models import LICENSES


def category_choices():
    from django.utils import translation

    from apps.taxonomy.services import category_tree
    roots, _idx = category_tree(translation.get_language())
    out = [("", "—")]

    def walk(nodes, depth):
        for n in nodes:
            out.append((n.pk, " " * depth + n.display))
            walk(n.kids, depth + 1)
    walk(roots, 0)
    return out


def tag_choices():
    from django.utils import translation

    from apps.taxonomy.services import names_map
    ids = list(Tag.objects.filter(is_active=True).values_list("id", flat=True))
    names = names_map("tag", ids, translation.get_language())
    return sorted(((i, names.get(i, i)) for i in ids), key=lambda x: x[1].casefold())


class ItemForm(forms.Form):
    kind = forms.ChoiceField(label=_("Type"), choices=[("prompt", _("Complete prompt")), ("fragment", _("Fragment"))])
    title = forms.CharField(label=_("Title"), max_length=300, required=False)
    summary = forms.CharField(label=_("Summary"), widget=forms.Textarea(attrs={"rows": 2}), required=False)
    body = forms.CharField(label=_("Prompt text"), strip=False,
                           widget=forms.Textarea(attrs={"rows": 14, "spellcheck": "false", "id": "prompt-body"}))
    language = forms.ChoiceField(label=_("Source language"), choices=[("", _("Detect automatically"))] +
                                 language_choices(), required=False)
    primary_category = forms.ChoiceField(label=_("Primary category"), required=False)
    extra_categories = forms.MultipleChoiceField(label=_("Additional categories"), required=False,
                                                 widget=forms.SelectMultiple(attrs={"size": 6}))
    tags = forms.MultipleChoiceField(label=_("Tags"), required=False, widget=forms.SelectMultiple(attrs={"size": 6}))
    license = forms.ChoiceField(label=_("License"), choices=LICENSES, initial="owned")
    redistribution = forms.ChoiceField(label=_("Sharing rights"), initial="allowed",
                                       choices=[("allowed", _("I may share this publicly")),
                                                ("unknown", _("Unknown")), ("denied", _("Not allowed"))])
    attribution = forms.CharField(label=_("Attribution"), max_length=500, required=False)
    allow_copies = forms.BooleanField(label=_("Allow others to save copies"), required=False, initial=True)
    variables = forms.CharField(label=_("Variables (one per line: name | description)"), required=False,
                                widget=forms.Textarea(attrs={"rows": 3}))
    locked = forms.CharField(label=_("Keep-verbatim passages (separate with a line containing ---)"),
                             required=False, strip=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        cats = category_choices()
        self.fields["primary_category"].choices = cats
        self.fields["extra_categories"].choices = cats[1:]
        self.fields["tags"].choices = tag_choices()

    def categories(self):
        primary = Category.objects.filter(pk=self.cleaned_data.get("primary_category") or None).first()
        extra = list(Category.objects.filter(pk__in=self.cleaned_data.get("extra_categories") or []))
        return primary, extra

    def tag_objects(self):
        return list(Tag.objects.filter(pk__in=self.cleaned_data.get("tags") or []))

    def variable_list(self):
        out = []
        for line in (self.cleaned_data.get("variables") or "").splitlines():
            if not line.strip():
                continue
            name, _sep, desc = line.partition("|")
            name = name.strip().strip("{} ")
            if name:
                out.append({"name": name[:60], "description": desc.strip()[:200]})
        return out

    def locked_list(self):
        raw = self.cleaned_data.get("locked") or ""
        return [p.strip("\n") for p in raw.split("\n---\n") if p.strip()]


class PasteForm(ItemForm):
    source_platform = forms.CharField(label=_("Source platform"), max_length=40, required=False)
    source_url = forms.URLField(label=_("Source URL"), required=False, assume_scheme="https")
    source_author = forms.CharField(label=_("Original author"), max_length=200, required=False)


class ImportForm(forms.Form):
    url = forms.URLField(label=_("Source URL"), assume_scheme="https")


class TranslationEditForm(forms.Form):
    title = forms.CharField(max_length=300, required=False)
    summary = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 12}), strip=False)
    lock = forms.BooleanField(required=False, initial=True)
