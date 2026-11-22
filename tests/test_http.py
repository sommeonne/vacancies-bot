import http.client
import io
import urllib.error
import urllib.request

import pytest

from vacancies_bot.http import USER_AGENT, FetchError, fetch


class FakeUrlopen:
    def __init__(self):
        self.requests = []
        self._action = None

    def respond(self, status, body):
        def action(req):
            if 200 <= status < 300:
                return _Response(body)
            raise urllib.error.HTTPError(req.full_url, status, "err", {}, io.BytesIO(body))

        self._action = action

    def raise_timeout(self):
        def action(req):
            raise TimeoutError("timed out")

        self._action = action

    def raise_exc(self, exc):
        def action(req):
            raise exc

        self._action = action

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        return self._action(req)


class _Response:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def fake_urlopen(monkeypatch):
    fake = FakeUrlopen()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return fake


def test_fetch_returns_body_and_sends_user_agent(fake_urlopen):
    fake_urlopen.respond(200, b"<rss/>")
    assert fetch("https://x.test/feed") == "<rss/>"
    assert fake_urlopen.requests[0].get_header("User-agent") == USER_AGENT


def test_fetch_4xx_raises_without_retry(fake_urlopen):
    fake_urlopen.respond(403, b"")
    with pytest.raises(FetchError, match="HTTP 403"):
        fetch("https://x.test/feed", sleep=lambda s: None)
    assert len(fake_urlopen.requests) == 1


def test_fetch_5xx_retries_then_raises(fake_urlopen):
    fake_urlopen.respond(503, b"")
    with pytest.raises(FetchError, match="HTTP 503"):
        fetch("https://x.test/feed", retries=2, sleep=lambda s: None)
    assert len(fake_urlopen.requests) == 3


def test_fetch_timeout_raises_fetch_error(fake_urlopen):
    fake_urlopen.raise_timeout()
    with pytest.raises(FetchError, match="timeout"):
        fetch("https://x.test/feed", retries=0, sleep=lambda s: None)


def test_fetch_urlerror_wrapping_timeout_raises_timeout(fake_urlopen):
    fake_urlopen.raise_exc(urllib.error.URLError(TimeoutError()))
    with pytest.raises(FetchError, match="timeout"):
        fetch("https://x.test/feed", retries=0, sleep=lambda s: None)


def test_fetch_urlerror_raises_network_error(fake_urlopen):
    fake_urlopen.raise_exc(urllib.error.URLError("x"))
    with pytest.raises(FetchError, match="network error"):
        fetch("https://x.test/feed", retries=0, sleep=lambda s: None)


@pytest.mark.parametrize(
    "exc", [ConnectionResetError(), http.client.IncompleteRead(b"")]
)
def test_fetch_read_errors_retry_then_raise_network_error(fake_urlopen, exc):
    fake_urlopen.raise_exc(exc)
    with pytest.raises(FetchError, match="network error"):
        fetch("https://x.test/feed", retries=2, sleep=lambda s: None)
    assert len(fake_urlopen.requests) == 3


def test_fetch_bad_encoding_raises_without_retry(fake_urlopen):
    fake_urlopen.respond(200, b"\xff\xfe")
    with pytest.raises(FetchError, match="encoding"):
        fetch("https://x.test/feed", sleep=lambda s: None)
    assert len(fake_urlopen.requests) == 1
