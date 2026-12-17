"""Chat-completion client for the model reasoner: one OpenAI-compatible call, standard library only.

Off unless AI3D_LLM_PROVIDER names a provider. Keys are read from the provider's own environment
variable and are never written to disk, logged or put into an error message.

  AI3D_LLM_PROVIDER  gemini | groq | openrouter | ollama   (unset or "none" = rules only)
  AI3D_LLM_MODEL     model id; optional where the preset has a default
  AI3D_LLM_BASE_URL  ollama only: server address, default http://127.0.0.1:11434/v1
  AI3D_LLM_TIMEOUT   seconds to wait for one answer
"""

from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional


class ProviderError(RuntimeError):
    """A provider could not be used. The message is safe to show in the chat."""


@dataclass(frozen=True)
class Preset:
    base_url: str
    key_env: Optional[str]  # None: no key needed (local server)
    model: Optional[str]    # None: AI3D_LLM_MODEL is required
    timeout: float


PRESETS: Dict[str, Preset] = {
    "gemini": Preset("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY",
                     "gemini-3.8-flash", 90),
    "groq": Preset("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b", 60),
    "openrouter": Preset("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", None, 120),
    "ollama": Preset("http://127.0.0.1:11434/v1", None, None, 240),  # CPU inference is slow
}

MAX_RESPONSE_BYTES = 2_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would repeat the Authorization header to wherever a redirect points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ChatClient:
    def __init__(self, name: str, base_url: str, model: str, key: Optional[str], timeout: float):
        self.name, self.model, self.timeout = name, model, timeout
        self.url = base_url.rstrip("/") + "/chat/completions"
        self._key = key

    @property
    def label(self) -> str:
        return f"{self.name} ({self.model})"

    def complete(self, messages: List[Dict[str, str]]) -> str:
        body = {"model": self.model, "messages": messages, "temperature": 0.2,
                "response_format": {"type": "json_object"}}
        headers = {"Content-Type": "application/json", "User-Agent": "ai-3d-studio"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        request = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"),
                                         headers=headers, method="POST")
        try:
            with urllib.request.build_opener(_NoRedirect).open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            exc.close()
            hint = {400: "the request or model id was rejected", 401: "the key was rejected",
                    403: "the key was rejected", 404: "the model or address was not found",
                    429: "the rate limit or free quota was reached"}.get(exc.code, "the request failed")
            raise ProviderError(f"{self.label}: {hint} (HTTP {exc.code})") from None
        except TimeoutError:
            raise ProviderError(f"{self.label}: no answer within {self.timeout:g}s") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError):
            raise ProviderError(f"{self.label}: could not connect") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ProviderError(f"{self.label}: the answer was too large")
        try:
            content = json.loads(raw)["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError(f"{self.label}: unexpected response format") from None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(f"{self.label}: empty answer")
        return content


class UnconfiguredClient:
    """A provider was selected but cannot be used yet; every call explains why."""

    def __init__(self, name: str, problem: str):
        self.name, self.label, self.problem = name, name, problem

    def complete(self, messages: List[Dict[str, str]]) -> str:
        raise ProviderError(self.problem)


def client_from_env(env: Optional[Mapping[str, str]] = None):
    """The configured client, or None when no provider is selected."""
    env = os.environ if env is None else env
    name = env.get("AI3D_LLM_PROVIDER", "").strip().lower()
    if name in ("", "none", "off", "rules"):
        return None
    preset = PRESETS.get(name)
    if preset is None:
        return UnconfiguredClient(name, f"AI3D_LLM_PROVIDER is '{name}'; use one of: {', '.join(PRESETS)}.")
    key = None
    if preset.key_env:
        key = env.get(preset.key_env, "").strip()
        if not key:
            return UnconfiguredClient(name, f"{name} is selected but {preset.key_env} is not set.")
    model = env.get("AI3D_LLM_MODEL", "").strip() or preset.model
    if not model:
        return UnconfiguredClient(name, f"{name} is selected but AI3D_LLM_MODEL is not set.")
    base_url = preset.base_url
    if name == "ollama":  # hosted addresses are fixed, so a key only ever goes to its own provider
        base_url = env.get("AI3D_LLM_BASE_URL", "").strip() or base_url
        if not base_url.lower().startswith(("http://", "https://")):
            return UnconfiguredClient(name, "AI3D_LLM_BASE_URL must start with http:// or https://.")
    try:
        timeout = float(env.get("AI3D_LLM_TIMEOUT", "") or preset.timeout)
    except ValueError:
        timeout = preset.timeout
    if not 0 < timeout <= 3600:
        timeout = preset.timeout
    return ChatClient(name, base_url, model, key, timeout)
