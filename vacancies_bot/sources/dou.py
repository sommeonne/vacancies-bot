import html
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import timezone
from email.utils import parsedate_to_datetime

from vacancies_bot.http import FetchError
from vacancies_bot.models import Vacancy
from vacancies_bot.sources import ParseError
from vacancies_bot.text import html_to_text

_BASE = "https://jobs.dou.ua/vacancies/feeds/?category=QA"
DOU_FEEDS: dict[str, str] = {
    "all": _BASE,
    "0-1": _BASE + "&exp=0-1",
    "1-3": _BASE + "&exp=1-3",
    "3-5": _BASE + "&exp=3-5",
    "5plus": _BASE + "&exp=5plus",
}
BUCKET_YEARS: dict[str, tuple[float, float]] = {
    "0-1": (0, 1), "1-3": (1, 3), "3-5": (3, 5), "5plus": (5, math.inf)}

_SALARY_MARKS = ("$", "€", "грн", "₴")
_LOCATION_MAP = {"віддалено": "remote", "за кордоном": "abroad"}


def parse_title(raw: str) -> tuple[str, str | None, str | None, str | None]:
    text = html.unescape(raw).strip()
    title, sep, rest = text.rpartition(" в ")
    if not sep:
        return text, None, None, None
    segments = [s.strip() for s in rest.split(", ")]
    company = segments[0] or None
    salary = None
    locations = []
    for seg in segments[1:]:
        if any(mark in seg for mark in _SALARY_MARKS):
            salary = seg
        elif seg:
            locations.append(_LOCATION_MAP.get(seg, seg))
    return title.strip(), company, salary, ", ".join(locations) or None


def parse_feed(xml_text: str, skipped: list[str] | None = None) -> list[Vacancy]:
    """Parse a feed. Malformed items are skipped; one reason per item goes to `skipped`."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ParseError(f"invalid XML: {e}") from e
    vacancies = []
    for item in root.iter("item"):
        try:
            vacancies.append(_parse_item(item))
        except ValueError as e:
            if skipped is not None:
                skipped.append(str(e))
    return vacancies


def _parse_item(item: ET.Element) -> Vacancy:
    link = (item.findtext("link") or "").strip()
    url = link.split("?", 1)[0]
    match = re.search(r"/vacancies/(\d+)/", url)
    if not match:
        raise ValueError(f"no vacancy id in link {link!r}")
    try:
        published = parsedate_to_datetime((item.findtext("pubDate") or "").strip())
    except (ValueError, TypeError) as e:
        raise ValueError(f"bad pubDate for {url}: {e}") from e
    if published.tzinfo is None:  # "-0000" dates come back naive
        published = published.replace(tzinfo=timezone.utc)
    title, company, salary, location = parse_title(item.findtext("title") or "")
    return Vacancy(
        source="dou",
        id=f"dou:{match.group(1)}",
        url=url,
        title=title,
        company=company,
        salary=salary,
        location=location,
        published=published,
        description=html_to_text(item.findtext("description") or ""),
    )


def merge_buckets(feeds: dict[str, list[Vacancy]]) -> list[Vacancy]:
    merged: dict[str, Vacancy] = {}
    ranges: dict[str, list[tuple[float, float]]] = {}
    for name, vacancies in feeds.items():
        for v in vacancies:
            merged.setdefault(v.id, v)
            if name in BUCKET_YEARS:
                ranges.setdefault(v.id, []).append(BUCKET_YEARS[name])
    for vid, rs in ranges.items():
        merged[vid].years = (min(r[0] for r in rs), max(r[1] for r in rs))
    return list(merged.values())


def collect(fetch: Callable[[str], str]) -> tuple[list[Vacancy], list[str]]:
    feeds: dict[str, list[Vacancy]] = {}
    warnings: list[str] = []
    for name, url in DOU_FEEDS.items():
        label = "all" if name == "all" else f"exp={name}"
        skipped: list[str] = []
        try:
            items = parse_feed(fetch(url), skipped)
        except FetchError as e:
            warnings.append(f"DOU: could not read feed {label} ({e})")
            continue
        except ParseError:
            warnings.append(f"DOU: feed {label} is not valid RSS")
            continue
        if skipped:
            warnings.append(f"DOU: feed {label} skipped {len(skipped)} malformed item(s)")
        elif not items:
            warnings.append(f"DOU: feed {label} returned no items")
        feeds[name] = items
    return merge_buckets(feeds), warnings
