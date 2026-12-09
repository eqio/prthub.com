"""Deterministic AI test double.

Importable only when settings.PRTHUB_AI_TEST_DOUBLE is True (prthub.settings.test). Behaviour is
controlled through a cache key so the web process, the worker and tests share it.
"""
import json
import re
import uuid

from django.conf import settings
from django.core.cache import cache

from .providers import ProviderError, ProviderTimeout, ProviderUnavailable, Result

from prthub import launch

if not getattr(settings, "PRTHUB_AI_TEST_DOUBLE", False):
    raise ImportError("The AI test double is only available under prthub.settings.test")

STATE_KEY = "fake-ai-state"
CALLS_KEY = "fake-ai-calls"


def fake_state():
    return cache.get(STATE_KEY) or {}


def set_fake_state(**kw):
    s = fake_state()
    s.update(kw)
    cache.set(STATE_KEY, s, None)


def reset_fake():
    cache.delete(STATE_KEY)
    cache.delete(CALLS_KEY)
    cache.delete_many([k for k in ("fake-ai-responses",)])


def calls():
    return cache.get(CALLS_KEY) or []


def _log_call(kind, **kw):
    c = calls()
    c.append({"kind": kind, **kw})
    cache.set(CALLS_KEY, c, None)


def _consume(flag):
    s = fake_state()
    n = s.get(flag, 0)
    if n:
        s[flag] = n - 1
        cache.set(STATE_KEY, s, None)
        return True
    return False


TRANSLATE_PREFIX = {"de": "DE", "fr": "FR", "ja": "JA", "zh-hans": "ZH", "en": "EN"}


def _translate(data, locale):
    m = data["MATERIAL"]
    tag = f"[{locale}]"
    body = m["body"]
    if fake_state().get("drop_literal"):
        body = body.replace(fake_state()["drop_literal"], "")
    return {"title": f"{tag} {m['title']}", "summary": f"{tag} {m['summary']}" if m["summary"] else "",
            "body": f"{tag}\n{body}"}


def _extract(data):
    body = data["MATERIAL"]["body"]
    title = data["MATERIAL"]["title"]
    paras = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    frags = []
    for p in paras[:6]:
        words = p.strip().split()
        if len(words) < 3:
            continue
        frags.append({"title": " ".join(words[:5]), "start_anchor": " ".join(words[:4]),
                      "end_anchor": " ".join(words[-3:])})
    low = (title + " " + body).casefold()
    tags = [t["id"] for t in data["taxonomy"]["tags"] if t["name"].casefold() in low][:6]
    cats = [c["id"] for c in data["taxonomy"]["categories"] if c["name"].casefold() in low]
    from apps.search.normalize import detect_language
    variables = [{"name": v, "description": "placeholder"} for v in re.findall(r"\{\{\s*(\w+)\s*\}\}", body)]
    from .validation import protected_literals
    return {"language": detect_language(title + "\n" + body), "title": title.strip()[:80] or "Untitled",
            "summary": (paras[0] if paras else body)[:160], "primary_category_id": cats[0] if cats else "",
            "extra_category_ids": cats[1:3], "task_type_id": "", "tag_ids": tags,
            "new_categories": [], "new_tags": ["needs-review-example"] if "novel" in low else [],
            "fragments": frags, "conditions": [], "variables": variables,
            "protected_terms": protected_literals(body)[:10]}


def _fuse(data):
    seen, lines = set(), []
    goal = data.get("GOAL")
    if goal:
        lines.append(f"Goal: {goal}")
        lines.append("")
    dropped = {d["drop"] for d in data.get("DECISIONS", [])}
    for frag in data["FRAGMENTS"]:
        if frag["id"] in dropped:
            continue
        for line in frag["text"].splitlines():
            key = line.strip().casefold()
            if key and key in seen:
                continue  # merge duplicate instructions
            seen.add(key)
            lines.append(line)
        lines.append("")
    text = "\n".join(lines).strip()
    if fake_state().get("drop_literal"):
        text = text.replace(fake_state()["drop_literal"], "")
    langs = data.get("OUTPUT_LANGUAGES") or []
    if fake_state().get("drop_english"):
        en = ""
    else:
        en = text if len(langs) > 1 else ""  # the double does not translate: same text stands in for English
    return {"fused_prompt": text, "fused_prompt_en": en, "conflicts": [], "notes": "fake fusion"}


class FakeProvider:
    name = "fake"

    def _responses(self):
        return cache.get("fake-ai-responses") or {}

    def submit(self, *, model, instructions, input_text, schema_name, schema, max_output_tokens, metadata):
        if fake_state().get("no_key"):
            raise ProviderUnavailable("No provider API key is configured.")
        if _consume("timeout_submit"):
            raise ProviderTimeout("submission timed out")
        data = json.loads(input_text)
        if schema_name == "translation":
            loc = next((k for k, v in launch.LOCALE_TAGS.items()
                        if v == data["target_language"]), data["target_language"])
            if loc in fake_state().get("fail_locales", []):
                raise ProviderError(f"fake failure for {loc}")
            out = _translate(data, loc)
        elif schema_name == "extraction":
            out = _extract(data)
        elif schema_name == "fusion":
            out = _fuse(data)
        else:
            out = {"ok": True}
        rid = f"resp_fake_{uuid.uuid4().hex[:12]}"
        r = self._responses()
        r[rid] = {"data": out, "in": len(input_text) // 4 + 50, "out": len(json.dumps(out)) // 4 + 10,
                  "model": model}
        cache.set("fake-ai-responses", r, None)
        _log_call("submit", schema=schema_name, model=model, rid=rid)
        return rid

    def fetch(self, response_id):
        r = self._responses().get(response_id)
        if r is None:
            raise ProviderError("response not found")
        return Result(data=r["data"], input_tokens=r["in"], output_tokens=r["out"], request_id=response_id,
                      model=r["model"])

    def wait(self, response_id, deadline_seconds):
        if _consume("timeout_wait"):
            raise ProviderTimeout("response still in progress")
        _log_call("fetch", rid=response_id)
        return self.fetch(response_id)

    # batch
    def batch_submit(self, *, model, requests, metadata):
        if fake_state().get("batch_submit_fails"):
            raise ProviderError("fake batch submit failure")
        bid = f"batch_fake_{uuid.uuid4().hex[:10]}"
        items = {}
        for custom_id, instructions, input_text, schema_name, schema, max_out in requests:
            data = json.loads(input_text)
            loc = next((k for k, v in launch.LOCALE_TAGS.items()
                        if v == data["target_language"]), data["target_language"])
            if loc in fake_state().get("fail_locales", []):
                items[custom_id] = {"error": f"fake failure for {loc}"}
            else:
                items[custom_id] = {"data": _translate(data, loc), "in": len(input_text) // 4 + 50, "out": 200}
        b = cache.get("fake-ai-batches") or {}
        b[bid] = {"items": items, "status": fake_state().get("batch_status", "completed"), "model": model}
        cache.set("fake-ai-batches", b, None)
        _log_call("batch_submit", batch=bid, n=len(requests))
        return bid, f"file_{bid}"

    def batch_status(self, batch_id):
        b = (cache.get("fake-ai-batches") or {}).get(batch_id)
        if b is None:
            raise ProviderError("batch not found")
        return {"status": b["status"], "output_file_id": f"out_{batch_id}", "error_file_id": ""}

    def batch_results(self, file_id):
        bid = file_id.removeprefix("out_")
        b = (cache.get("fake-ai-batches") or {}).get(bid, {"items": {}})
        order = list(b["items"].items())
        if fake_state().get("batch_reverse"):
            order.reverse()
        if fake_state().get("batch_duplicate"):
            order = order + order
        for cid, it in order:
            if "error" in it:
                yield cid, None, it["error"]
            else:
                yield cid, Result(data=it["data"], input_tokens=it["in"], output_tokens=it["out"],
                                  request_id=f"resp_{cid}", model=b["model"]), ""

    def list_models(self):
        return ["gpt-5-mini", "gpt-test-double"]

    def probe_structured(self, model):
        return True
