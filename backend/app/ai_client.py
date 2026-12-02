"""Replaceable AI model client (OpenAI-compatible chat completions).

Works with any server that implements POST {base}/chat/completions with
image_url content parts: Ollama, LM Studio, llama.cpp server, vLLM, or a
hosted provider. Configure with CAPTIONCRAFT_AI_* environment variables (see
config.py). Credentials are never hard-coded.

If no model is configured, callers get an `ai_not_configured` error – there
is deliberately no fallback that fabricates analysis or suggestions.

To swap providers, implement the same `chat()` / `status()` interface.
"""

import base64
import json
import logging
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config
from .errors import ProcessingError

logger = logging.getLogger("captioncraft.ai")

STATUS_CACHE_SECONDS = 15

NOT_CONFIGURED_MESSAGE = (
    "No AI model is configured. Set CAPTIONCRAFT_AI_BASE_URL and CAPTIONCRAFT_AI_VISION_MODEL "
    "(an OpenAI-compatible server with a vision model, e.g. Ollama) and restart the backend."
)


def is_configured() -> bool:
    return bool(config.AI_BASE_URL and config.AI_VISION_MODEL)


def image_part(path: Path) -> dict:
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}


def parse_json_object(text: str) -> dict:
    """Extracts the first JSON object from a model reply (tolerates ``` fences and prose)."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            value = json.loads(cleaned[start:end + 1])
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
    raise ProcessingError("ai_bad_response", "The AI model returned a response that could not be read.", 502)


class OpenAICompatibleClient:
    def __init__(self, base_url: str, api_key: str, vision_model: str, text_model: str, timeout: int):
        self.base_url = base_url
        self.api_key = api_key
        self.vision_model = vision_model
        self.text_model = text_model
        self.timeout = timeout
        self._status: dict | None = None
        self._status_at = 0.0

    # -- HTTP ---------------------------------------------------------------

    def _request(self, method: str, path: str, body: dict | None = None, timeout: float | None = None) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code in (401, 403):
                raise ProcessingError("ai_auth_failed", "The AI provider rejected the API key.", 502)
            if exc.code == 404:
                raise ProcessingError(
                    "ai_model_not_found",
                    "The AI provider could not find the configured model. Check CAPTIONCRAFT_AI_*_MODEL.",
                    502,
                )
            if exc.code == 429:
                raise ProcessingError("ai_rate_limited", "The AI provider is rate-limiting requests. Try again shortly.", 503)
            raise ProcessingError("ai_request_failed", f"The AI provider returned an error ({exc.code}).", 502) from ValueError(detail)
        except (socket.timeout, TimeoutError):
            raise ProcessingError("ai_timeout", "The AI model took too long to respond.", 504)
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise ProcessingError("ai_timeout", "The AI model took too long to respond.", 504)
            raise ProcessingError(
                "ai_unreachable", f"Could not reach the AI server at {self.base_url}. Is it running?", 503
            )
        except json.JSONDecodeError:
            raise ProcessingError("ai_bad_response", "The AI server returned invalid JSON.", 502)

    # -- Public API -----------------------------------------------------------

    def chat(self, messages: list[dict], *, vision: bool = False, max_tokens: int = 800, temperature: float = 0.4) -> dict:
        """Sends a chat request expecting a JSON object reply; returns the parsed object."""
        body = {
            "model": self.vision_model if vision else self.text_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        started = time.monotonic()
        try:
            reply = self._request("POST", "/chat/completions", body)
        except ProcessingError as exc:
            # Some servers don't support response_format; retry once without it.
            if exc.code != "ai_request_failed":
                raise
            body.pop("response_format")
            reply = self._request("POST", "/chat/completions", body)
        try:
            content = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProcessingError("ai_bad_response", "The AI server returned an unexpected response.", 502)
        if isinstance(content, list):  # Some servers return content parts.
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        logger.info("AI %s call took %.1fs", "vision" if vision else "text", time.monotonic() - started)
        return parse_json_object(content or "")

    def status(self) -> dict:
        """Checks reachability (cached briefly) without exposing credentials."""
        now = time.monotonic()
        if self._status and now - self._status_at < STATUS_CACHE_SECONDS:
            return self._status
        info = {
            "configured": True,
            "reachable": False,
            "base_url": self.base_url,
            "vision_model": self.vision_model,
            "text_model": self.text_model,
            "message": None,
        }
        try:
            self._request("GET", "/models", timeout=5)
            info["reachable"] = True
        except ProcessingError as exc:
            info["message"] = exc.message
        self._status, self._status_at = info, now
        return info


_client: OpenAICompatibleClient | None = None


def get_client() -> OpenAICompatibleClient:
    """Returns the configured client or raises `ai_not_configured`."""
    global _client
    if not is_configured():
        raise ProcessingError("ai_not_configured", NOT_CONFIGURED_MESSAGE, 503)
    if _client is None:
        _client = OpenAICompatibleClient(
            config.AI_BASE_URL, config.AI_API_KEY, config.AI_VISION_MODEL, config.AI_TEXT_MODEL, config.AI_TIMEOUT_SECONDS
        )
    return _client


def ai_status() -> dict:
    if not is_configured():
        return {
            "configured": False,
            "reachable": False,
            "base_url": None,
            "vision_model": None,
            "text_model": None,
            "message": NOT_CONFIGURED_MESSAGE,
        }
    return get_client().status()
