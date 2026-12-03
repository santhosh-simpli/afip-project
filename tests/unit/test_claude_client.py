import io
import json
import socket
import urllib.error

import pytest

from afip.claude_client import AnthropicClient
from afip.errors import ClaudeError

KEY = "sk-live-SECRET-VALUE"


class _Resp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _ok(text, stop_reason="end_turn"):
    body = json.dumps(
        {"content": [{"type": "text", "text": text}], "stop_reason": stop_reason}
    ).encode()
    return lambda req, timeout: _Resp(body)


def _raising(exc):
    def opener(req, timeout):
        raise exc

    return opener


def test_success_returns_the_text_of_the_reply():
    client = AnthropicClient(api_key=KEY, model="claude-sonnet-4-6", opener=_ok('{"figures": []}'))
    assert client.propose("prompt") == '{"figures": []}'


def test_refusal_is_a_claude_error():
    client = AnthropicClient(
        api_key=KEY, model="m", opener=_ok("no", stop_reason="refusal")
    )
    with pytest.raises(ClaudeError) as info:
        client.propose("prompt")
    assert info.value.reason == "refusal"


def test_cut_off_reply_is_a_claude_error():
    client = AnthropicClient(
        api_key=KEY, model="m", opener=_ok("{", stop_reason="max_tokens")
    )
    with pytest.raises(ClaudeError) as info:
        client.propose("prompt")
    assert info.value.reason == "cut_off"


def test_timeout_is_a_claude_error():
    client = AnthropicClient(api_key=KEY, model="m", opener=_raising(socket.timeout()))
    with pytest.raises(ClaudeError) as info:
        client.propose("prompt")
    assert info.value.reason == "timeout"


def test_authentication_failure_is_a_claude_error():
    err = urllib.error.HTTPError("https://x", 401, "unauthorized", {}, io.BytesIO(b""))
    client = AnthropicClient(api_key=KEY, model="m", opener=_raising(err))
    with pytest.raises(ClaudeError) as info:
        client.propose("prompt")
    assert info.value.reason == "auth"


def test_rate_limit_is_a_claude_error():
    err = urllib.error.HTTPError("https://x", 429, "slow down", {}, io.BytesIO(b""))
    client = AnthropicClient(api_key=KEY, model="m", opener=_raising(err))
    with pytest.raises(ClaudeError) as info:
        client.propose("prompt")
    assert info.value.reason == "rate_limit"


def test_error_text_never_contains_the_api_key():
    err = urllib.error.HTTPError("https://x", 500, KEY, {}, io.BytesIO(KEY.encode()))
    client = AnthropicClient(api_key=KEY, model="m", opener=_raising(err))
    with pytest.raises(ClaudeError) as info:
        client.propose("prompt")
    assert KEY not in str(info.value)
    assert KEY not in repr(info.value)


def test_request_asks_for_the_configured_token_budget():
    seen = {}

    def opener(req, timeout):
        seen["body"] = json.loads(req.data)
        seen["timeout"] = timeout
        return _Resp(json.dumps({"content": [{"type": "text", "text": "{}"}]}).encode())

    AnthropicClient(api_key=KEY, model="m", opener=opener).propose("p")
    assert seen["body"]["max_tokens"] == 8192
    assert seen["timeout"] < 60  # NFR-004: one fixture must finish inside 60 seconds
