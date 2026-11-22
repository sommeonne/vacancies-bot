import io
import json
import urllib.error

import pytest

from vacancies_bot import telegram
from vacancies_bot.telegram import TelegramError, _post_json, send


def test_send_posts_html_without_preview():
    calls = []
    send("T0K", "42", "<b>hi</b>", post=lambda url, body: calls.append((url, body)) or {"ok": True})
    assert calls == [("https://api.telegram.org/botT0K/sendMessage",
                      {"chat_id": "42", "text": "<b>hi</b>", "parse_mode": "HTML",
                       "link_preview_options": {"is_disabled": True}})]


def test_send_raises_on_api_error():
    with pytest.raises(TelegramError, match="can't parse entities"):
        send("T", "1", "<b>", post=lambda u, b: {"ok": False, "description": "Bad Request: can't parse entities"})


def test_send_error_without_description():
    with pytest.raises(TelegramError):
        send("T", "1", "x", post=lambda u, b: {"ok": False})


def test_send_error_hides_token_in_description():
    with pytest.raises(TelegramError) as info:
        send("SECRET", "1", "x", post=lambda u, b: {"ok": False, "description": "bad url /botSECRET/x"})
    assert "SECRET" not in str(info.value)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_post_json_sends_json_and_parses(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["body"] = json.loads(request.data)
        seen["timeout"] = timeout
        seen["content_type"] = request.get_header("Content-type")
        return FakeResponse(b'{"ok": true}')

    monkeypatch.setattr(telegram.urllib.request, "urlopen", fake_urlopen)
    assert _post_json("https://x/y", {"a": "ё"}) == {"ok": True}
    assert seen == {"url": "https://x/y", "body": {"a": "ё"}, "timeout": 20,
                    "content_type": "application/json"}


def test_post_json_returns_body_for_http_4xx(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "Bad", {}, io.BytesIO(b'{"ok": false, "description": "nope"}'))

    monkeypatch.setattr(telegram.urllib.request, "urlopen", fake_urlopen)
    assert _post_json("https://x/y", {}) == {"ok": False, "description": "nope"}


def test_post_json_non_json_error_body(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 502, "Bad Gateway", {}, io.BytesIO(b"<html>502</html>"))

    monkeypatch.setattr(telegram.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(TelegramError, match="502"):
        _post_json("https://x/y", {})


def test_post_json_non_json_success_body(monkeypatch):
    monkeypatch.setattr(telegram.urllib.request, "urlopen", lambda r, timeout: FakeResponse(b"<html>"))
    with pytest.raises(TelegramError):
        _post_json("https://x/y", {})


def test_network_error_does_not_leak_token(monkeypatch):
    url = "https://api.telegram.org/botSECRET/sendMessage"

    def fake_urlopen(request, timeout):
        raise urllib.error.URLError(f"cannot reach {url}")

    monkeypatch.setattr(telegram.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(TelegramError) as info:
        send("SECRET", "1", "x")
    assert "SECRET" not in str(info.value)
    assert info.value.__suppress_context__  # the traceback must not print the original error


def test_timeout_does_not_leak_token(monkeypatch):
    def fake_urlopen(request, timeout):
        raise TimeoutError(f"timed out {request.full_url}")

    monkeypatch.setattr(telegram.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(TelegramError) as info:
        send("SECRET", "1", "x")
    assert "SECRET" not in str(info.value)


def _retry_post(responses):
    calls = []

    def post(url, body):
        calls.append(body)
        return responses[len(calls) - 1]

    return post, calls


def test_send_retries_once_on_429():
    post, calls = _retry_post([
        {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 2}},
        {"ok": True},
    ])
    pauses = []
    send("T", "1", "x", post=post, sleep=pauses.append)
    assert len(calls) == 2 and pauses == [2]


def test_send_raises_when_429_repeats():
    too_many = {"ok": False, "error_code": 429, "description": "Too Many Requests: SECRET",
                "parameters": {"retry_after": 1}}
    post, calls = _retry_post([too_many, too_many])
    with pytest.raises(TelegramError) as info:
        send("SECRET", "1", "x", post=post, sleep=lambda s: None)
    assert len(calls) == 2 and "SECRET" not in str(info.value)


def test_send_does_not_wait_for_long_retry_after():
    post, calls = _retry_post([
        {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 31}}])
    pauses = []
    with pytest.raises(TelegramError):
        send("T", "1", "x", post=post, sleep=pauses.append)
    assert len(calls) == 1 and pauses == []
