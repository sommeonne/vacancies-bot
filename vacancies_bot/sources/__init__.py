from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


class ParseError(Exception):
    """A feed could not be parsed."""


def parse_pub_date(raw: str | None, url: str) -> datetime:
    """Parse an RSS pubDate into a tz-aware datetime. Raises ValueError."""
    try:
        published = parsedate_to_datetime((raw or "").strip())
    except (ValueError, TypeError) as e:
        raise ValueError(f"bad pubDate for {url}: {e}") from e
    if published.tzinfo is None:  # "-0000" dates come back naive
        published = published.replace(tzinfo=timezone.utc)
    return published
