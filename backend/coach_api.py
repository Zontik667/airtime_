"""Calls an external language-model API for the AI Coach (standard library only).

Configure in .env, the key stays on the server and is never sent to the browser:
  COACH_API_KEY   required. A key starting with "sk-ant-" is treated as Anthropic,
                  anything else as an OpenAI-compatible service.
  COACH_API_URL   optional. Base URL or full endpoint of your service.
  COACH_MODEL     optional. Model name.
  COACH_FORMAT    optional. "anthropic" or "openai" to override auto-detection.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("airtime.coach")

TIMEOUT_S = 40
MAX_REPLY_CHARS = 4000
DEFAULTS = {
    "anthropic": ("https://api.anthropic.com/v1/messages", "claude-sonnet-5-5"),
    "openai": ("https://api.openai.com/v1/chat/completions", "gpt-4o-mini"),
}


class CoachError(Exception):
    """A problem with the coach service, with a message safe to show to the user."""


def detect_format(key: str, fmt: str | None = None) -> str:
    fmt = (fmt or "").strip().lower()
    if fmt in DEFAULTS:
        return fmt
    return "anthropic" if key.startswith("sk-ant-") else "openai"


def endpoint(fmt: str, url: str | None) -> str:
    """Full endpoint from a base URL or an already complete endpoint."""
    if not url or not url.strip():
        return DEFAULTS[fmt][0]
    url = url.strip().rstrip("/")
    if fmt == "anthropic":
        if url.endswith("/messages"):
            return url
        return url + ("/messages" if url.endswith("/v1") else "/v1/messages")
    return url if url.endswith("/chat/completions") else url + "/chat/completions"


def build_request(fmt: str, key: str, model: str, system: str, messages: list[dict]):
    """Return (headers, body) for the chosen API format."""
    if fmt == "anthropic":
        return ({"content-type": "application/json", "x-api-key": key,
                 "anthropic-version": "2023-06-01"},
                {"model": model, "max_tokens": 800, "system": system, "messages": messages})
    return ({"content-type": "application/json", "authorization": f"Bearer {key}"},
            {"model": model, "messages": [{"role": "system", "content": system}] + messages})


def parse_reply(fmt: str, data: dict) -> str:
    try:
        if fmt == "anthropic":
            text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
        else:
            text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, AttributeError):
        raise CoachError("The coach service returned an unexpected answer.") from None
    text = (text or "").strip()
    if not text:
        raise CoachError("The coach service returned an empty answer.")
    return text[:MAX_REPLY_CHARS]


def post_json(url: str, headers: dict, body: dict) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as e:
        detail = e.read(500).decode("utf-8", "replace")
        log.warning("coach API error %s: %s", e.code, detail)   # never log the key
        if e.code in (401, 403):
            raise CoachError("The coach service rejected the API key. "
                             "Check COACH_API_KEY in .env.") from None
        if e.code == 429:
            raise CoachError("The coach service is busy or the quota is used up. "
                             "Try again later.") from None
        raise CoachError(f"The coach service failed (HTTP {e.code}).") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise CoachError("Cannot reach the coach service. Check COACH_API_URL "
                         "and the connection.") from None
    except ValueError:
        raise CoachError("The coach service returned an unexpected answer.") from None


class ApiCoachProvider:
    is_ai = True

    def __init__(self, key: str, url: str | None = None, model: str | None = None,
                 fmt: str | None = None, transport=post_json):
        self.fmt = detect_format(key, fmt)
        self.key = key
        self.url = endpoint(self.fmt, url)
        self.model = model or DEFAULTS[self.fmt][1]
        self.name = f"AI coach · {self.model}"
        self._post = transport

    @classmethod
    def from_env(cls) -> "ApiCoachProvider | None":
        key = os.getenv("COACH_API_KEY", "").strip()
        if not key:
            return None
        return cls(key, os.getenv("COACH_API_URL"), os.getenv("COACH_MODEL") or None,
                   os.getenv("COACH_FORMAT"))

    def ask(self, system: str, messages: list[dict]) -> str:
        headers, body = build_request(self.fmt, self.key, self.model, system, messages)
        return parse_reply(self.fmt, self._post(self.url, headers, body))
