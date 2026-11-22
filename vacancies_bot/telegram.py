import json
import urllib.error
import urllib.request
from collections.abc import Callable


class TelegramError(Exception):
    pass


def _post_json(url: str, body: dict) -> dict:
    # Errors raised here must not include the URL: it contains the bot token.
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            payload = exc.read()
            try:
                return json.loads(payload)
            except ValueError:
                raise TelegramError(f"Telegram returned HTTP {status} with a non-JSON body") from None
        try:
            return json.loads(payload)
        except ValueError:
            raise TelegramError("Telegram returned a non-JSON body") from None
    except TelegramError:
        raise
    except (OSError, ValueError) as exc:  # URLError, timeouts, connection resets
        raise TelegramError(f"network error: {type(exc).__name__}") from None


def send(token: str, chat_id: str, text: str, *, post: Callable[[str, dict], dict] = _post_json) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    response = post(url, body)
    if not response.get("ok"):
        description = str(response.get("description", "unknown error"))
        if token:
            description = description.replace(token, "***")
        raise TelegramError(f"Telegram API error: {description}")
