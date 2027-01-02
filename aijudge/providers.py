"""LLM providers. The platform talks to an OpenAI-compatible chat endpoint (Ollama by default).

Tests replace the provider with ``MockProvider``; no test needs a running model.
"""

import json
import urllib.error
import urllib.request

from django.conf import settings


class ProviderError(Exception):
    """The model could not be reached, timed out, refused, or rate-limited us."""


class OpenAICompatibleProvider:
    def __init__(self, base_url=None, model=None, api_key=None, timeout=None):
        self.base_url = (base_url or settings.AI_BASE_URL).rstrip("/")
        self.model = model or settings.AI_MODEL
        self.api_key = api_key if api_key is not None else settings.AI_API_KEY
        self.timeout = timeout or settings.AI_TIMEOUT_S

    def complete(self, prompt):
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You reply with one JSON object only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(f"{self.base_url}/chat/completions", data=json.dumps(payload).encode(),
                                         headers=headers, method="POST")
        try:
            # Bandit B310 accepted: base_url is settings.AI_BASE_URL, which settings.py restricts to http(s).
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # nosec B310
                data = json.load(response)
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"AI provider returned HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("AI provider unavailable or sent an unreadable reply") from None


class MockProvider:
    """Returns queued replies; raises ``ProviderError`` for replies that are exceptions."""

    model = "mock"

    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.prompts = []

    def complete(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0) if self.replies else "{}"
        if isinstance(reply, Exception):
            raise reply
        return reply


def ai_enabled():
    """Whether AI features are on: configured, and not switched off by the administrator.

    Pages use this to tell students that AI is used, so it must match what get_provider() does.
    """
    from siteconfig.services import ai_switched_on

    return ai_switched_on()


def get_provider():
    if not ai_enabled():
        return None
    return OpenAICompatibleProvider()
