"""Server-side provider adapters. OpenAI is the default integration.

All provider input is the minimum text needed for the task. Results are validated JSON
(structured outputs).  Background mode is used for interactive calls so that the response
id is persisted *before* waiting; after a restart or timeout the job reconciles by id
instead of resending.
"""
import io
import json
import logging
import time
from dataclasses import dataclass, field

from django.conf import settings

from apps.core.logging import redact
from prthub import launch

log = logging.getLogger(__name__)


class ProviderError(Exception):
    pass


class ProviderUnavailable(ProviderError):
    """No credentials / provider disabled — site keeps working without AI."""


class TransientProviderError(ProviderError):
    pass


class ProviderTimeout(TransientProviderError):
    """Submission outcome unknown (ambiguous)."""


@dataclass
class Result:
    data: dict
    input_tokens: int = 0
    output_tokens: int = 0
    request_id: str = ""
    model: str = ""
    status: str = "completed"
    raw: dict = field(default_factory=dict)


def _schema_format(name, schema):
    return {"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}}


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key, base_url=None, timeout=None):
        import openai
        self._openai = openai
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url or settings.OPENAI_BASE_URL,
                                    timeout=timeout or launch.PROVIDER_TIMEOUT_SECONDS, max_retries=0)

    # --- interactive structured calls ------------------------------------------------
    def submit(self, *, model, instructions, input_text, schema_name, schema, max_output_tokens, metadata):
        """Start a background response; returns its id immediately."""
        try:
            r = self.client.responses.create(
                model=model, instructions=instructions, input=input_text, background=True, store=True,
                text=_schema_format(schema_name, schema), max_output_tokens=max_output_tokens,
                metadata={k: str(v)[:500] for k, v in metadata.items()})
        except self._openai.APITimeoutError as e:
            raise ProviderTimeout("submission timed out") from e
        except self._openai.APIConnectionError as e:
            raise ProviderTimeout("connection lost during submission") from e
        except self._openai.RateLimitError as e:
            raise TransientProviderError("rate limited") from e
        except self._openai.AuthenticationError as e:
            raise ProviderUnavailable("authentication failed") from e
        except self._openai.APIStatusError as e:
            if e.status_code >= 500:
                raise TransientProviderError(f"provider error {e.status_code}") from e
            raise ProviderError(redact(f"provider rejected request: {e.status_code} {e.message}")) from e
        return r.id

    def fetch(self, response_id):
        try:
            r = self.client.responses.retrieve(response_id)
        except (self._openai.APITimeoutError, self._openai.APIConnectionError) as e:
            raise TransientProviderError("retrieve failed") from e
        except self._openai.NotFoundError as e:
            raise ProviderError("response not found") from e
        return self._to_result(r)

    def wait(self, response_id, deadline_seconds):
        end = time.monotonic() + deadline_seconds
        delay = 0.5
        while True:
            res = self.fetch(response_id)
            if res.status not in ("queued", "in_progress"):
                return res
            if time.monotonic() > end:
                raise ProviderTimeout("response still in progress")
            time.sleep(delay)
            delay = min(delay * 1.5, 4)

    def _to_result(self, r):
        status = getattr(r, "status", "completed")
        usage = getattr(r, "usage", None)
        data = {}
        if status == "completed":
            text = getattr(r, "output_text", "") or ""
            try:
                data = json.loads(text)
            except ValueError as e:
                raise ProviderError("provider returned invalid JSON") from e
        elif status in ("failed", "cancelled", "incomplete"):
            err = getattr(r, "error", None) or getattr(r, "incomplete_details", None)
            raise ProviderError(redact(f"response {status}: {err}"))
        return Result(data=data, input_tokens=getattr(usage, "input_tokens", 0) or 0,
                      output_tokens=getattr(usage, "output_tokens", 0) or 0, request_id=r.id,
                      model=getattr(r, "model", ""), status=status)

    # --- batch ---------------------------------------------------------------------------
    def batch_submit(self, *, model, requests, metadata):
        """requests: [(custom_id, instructions, input_text, schema_name, schema, max_output_tokens)]"""
        lines = []
        for custom_id, instructions, input_text, schema_name, schema, max_out in requests:
            lines.append(json.dumps({
                "custom_id": custom_id, "method": "POST", "url": "/v1/responses",
                "body": {"model": model, "instructions": instructions, "input": input_text,
                         "text": _schema_format(schema_name, schema), "max_output_tokens": max_out}},
                ensure_ascii=False))
        buf = io.BytesIO("\n".join(lines).encode("utf-8"))
        buf.name = "prthub-batch.jsonl"
        f = self.client.files.create(file=buf, purpose="batch")
        b = self.client.batches.create(input_file_id=f.id, endpoint="/v1/responses", completion_window="24h",
                                       metadata={k: str(v)[:500] for k, v in metadata.items()})
        return b.id, f.id

    def batch_status(self, batch_id):
        b = self.client.batches.retrieve(batch_id)
        return {"status": b.status, "output_file_id": getattr(b, "output_file_id", None) or "",
                "error_file_id": getattr(b, "error_file_id", None) or ""}

    def batch_results(self, file_id):
        """Yields (custom_id, Result | None, error_message)."""
        content = self.client.files.content(file_id).text
        for line in content.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cid = row.get("custom_id")
            resp = row.get("response") or {}
            body = resp.get("body") or {}
            if row.get("error") or resp.get("status_code", 200) >= 400:
                yield cid, None, redact(str(row.get("error") or body.get("error")))[:300]
                continue
            text = ""
            for out in body.get("output", []):
                for c in out.get("content", []) or []:
                    if c.get("type") == "output_text":
                        text += c.get("text", "")
            usage = body.get("usage") or {}
            try:
                data = json.loads(text)
            except ValueError:
                yield cid, None, "invalid JSON"
                continue
            yield cid, Result(data=data, input_tokens=usage.get("input_tokens", 0),
                              output_tokens=usage.get("output_tokens", 0), request_id=body.get("id", ""),
                              model=body.get("model", "")), ""

    # --- setup -----------------------------------------------------------------------------
    def list_models(self):
        return sorted(m.id for m in self.client.models.list())

    def probe_structured(self, model):
        r = self.client.responses.create(
            model=model, input="Return ok=true.", max_output_tokens=200,
            text=_schema_format("probe", {"type": "object", "properties": {"ok": {"type": "boolean"}},
                                          "required": ["ok"], "additionalProperties": False}))
        return json.loads(r.output_text).get("ok") is True


def get_provider(provider="openai", secret=None):
    if getattr(settings, "PRTHUB_AI_TEST_DOUBLE", False):
        from .testing import FakeProvider
        return FakeProvider()
    from .keys import active_secret
    secret = secret or active_secret(provider)
    if not secret:
        raise ProviderUnavailable("No provider API key is configured.")
    if provider != "openai":
        raise ProviderUnavailable(f"Unsupported provider {provider}")
    return OpenAIProvider(secret)


def provider_available(provider="openai"):
    if getattr(settings, "PRTHUB_AI_TEST_DOUBLE", False):
        from .testing import fake_state
        return not fake_state().get("no_key")
    from .keys import active_secret
    return bool(active_secret(provider))
