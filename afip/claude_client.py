"""AG-02 model client (KTD1): standard library only, one request, no retries.

Every failure becomes ClaudeError with a short reason. Messages never include
the API key or the HTTP response body.
"""
import http.client
import json
import socket
import urllib.error
import urllib.request

from afip.errors import ClaudeError

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: the API key must not travel to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ClaudeError("http_error")


class AnthropicClient:
    def __init__(self, api_key: str, model: str, timeout: float = 55, opener=None, max_tokens: int = 8192):
        self._api_key = api_key
        self._model = model
        self._timeout = timeout
        self._max_tokens = max_tokens
        self._opener = opener or urllib.request.build_opener(_NoRedirect()).open

    def propose(self, prompt: str) -> str:
        body = json.dumps({
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        req = urllib.request.Request(
            API_URL,
            data=body,
            method="POST",
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": API_VERSION,
                "content-type": "application/json",
            },
        )
        try:
            with self._opener(req, timeout=self._timeout) as resp:
                payload = json.loads(resp.read())
        except ClaudeError:
            raise
        except (socket.timeout, TimeoutError):
            raise ClaudeError("timeout") from None
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                raise ClaudeError("auth") from None
            if err.code == 429:
                raise ClaudeError("rate_limit") from None
            raise ClaudeError("http_error") from None
        except urllib.error.URLError as err:
            if isinstance(err.reason, (socket.timeout, TimeoutError)):
                raise ClaudeError("timeout") from None
            raise ClaudeError("network") from None
        except (http.client.HTTPException, OSError):
            raise ClaudeError("network") from None
        except (json.JSONDecodeError, ValueError):
            raise ClaudeError("malformed") from None

        if not isinstance(payload, dict):
            raise ClaudeError("malformed")
        stop = payload.get("stop_reason")
        if stop == "refusal":
            raise ClaudeError("refusal")
        if stop == "max_tokens":
            raise ClaudeError("cut_off")
        content = payload.get("content")
        if not isinstance(content, list):
            raise ClaudeError("malformed")
        text = "".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
        )
        if not text:
            raise ClaudeError("malformed")
        return text
