import http.client
import time
import urllib.error
import urllib.request
from collections.abc import Callable

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"


class FetchError(Exception):
    pass


def fetch(
    url: str,
    *,
    timeout: float = 20.0,
    retries: int = 2,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    error = FetchError("network error")
    for attempt in range(retries + 1):
        if attempt:
            sleep(2)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code < 500:
                raise FetchError(f"HTTP {exc.code}") from exc
            error = FetchError(f"HTTP {exc.code}")
        except TimeoutError:
            error = FetchError("timeout")
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                error = FetchError("timeout")
            else:
                error = FetchError("network error")
        except UnicodeDecodeError as exc:
            raise FetchError("bad encoding") from exc
        except (OSError, http.client.HTTPException):
            error = FetchError("network error")
    raise error
