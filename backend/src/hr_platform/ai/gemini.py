"""Minimal REST probe; no application route, queue, retry, or fallback."""
from dataclasses import dataclass
from http.client import HTTPException
import json
import re
import socket
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from hr_platform.ai.contracts import OutputError, validate_result
from hr_platform.ai.prompts import build_request, canonical

MAX_RESPONSE_BYTES = 1024 * 1024


class ProviderError(RuntimeError):
    def __init__(self, code: str, *, status: int | None = None):
        self.code = code
        self.status = status
        super().__init__(code)  # Never include raw URL, headers, response, or exception.


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class Generation:
    result: dict
    actual_model: str
    usage: dict[str, int]


class GeminiProbe:
    def __init__(self, key: str, model: str, *, opener=None):
        if not key or not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            raise ValueError("GEMINI_API_KEY must contain only API token characters")
        if not re.fullmatch(r"gemini-[a-z0-9.-]{1,80}", model):
            raise ValueError("Configure a literal Gemini model ID")
        self._key = key
        self.model = model
        self._opener = opener if opener is not None else build_opener(NoRedirect())

    def generate(self, kind: str, language: str, basis: dict) -> Generation:
        from hr_platform.ai.pii import provider_basis
        body = build_request(kind, language, provider_basis(basis))
        request = Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            data=canonical(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key},
        )
        try:
            with self._opener.open(request, timeout=45) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ProviderError("response_too_large")
        except HTTPError as error:
            status = error.code
            error.close()
            code = {400: "request_rejected", 401: "credentials_rejected", 403: "access_denied", 404: "model_unavailable", 429: "quota_exhausted"}.get(status, "provider_unavailable" if status >= 500 else "http_rejected")
            raise ProviderError(code, status=status) from None
        except (URLError, TimeoutError, socket.timeout, OSError, HTTPException):
            raise ProviderError("network_failure") from None
        try:
            payload = json.loads(raw)
            candidates = payload.get("candidates", [])
            if len(candidates) != 1 or candidates[0].get("finishReason") != "STOP":
                raise ProviderError("generation_incomplete")
            parts = candidates[0]["content"]["parts"]
            if any(set(part) - {"text", "thought", "thoughtSignature"} for part in parts):
                raise ProviderError("unexpected_output")
            text = "".join(part["text"] for part in parts if not part.get("thought", False))
            checked = validate_result(kind, basis, text)
            actual = payload["modelVersion"]
            if not isinstance(actual, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,120}", actual):
                raise ProviderError("model_version_missing")
            usage = {name: value for name, value in payload.get("usageMetadata", {}).items() if name in {"promptTokenCount", "candidatesTokenCount", "totalTokenCount", "thoughtsTokenCount"} and type(value) is int and value >= 0}
            return Generation(checked.model_dump(mode="json"), actual, usage)
        except OutputError:
            raise ProviderError("invalid_result") from None
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise ProviderError("invalid_response") from None
