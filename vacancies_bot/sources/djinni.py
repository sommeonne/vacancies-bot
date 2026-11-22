import json
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass

from vacancies_bot.http import FetchError
from vacancies_bot.models import Vacancy
from vacancies_bot.sources import ParseError, parse_pub_date
from vacancies_bot.text import html_to_text

DJINNI_FEEDS: dict[str, str] = {
    "QA": "https://djinni.co/jobs/rss/?primary_keyword=QA",
    "QA Automation": "https://djinni.co/jobs/rss/?primary_keyword=QA+Automation",
}

_CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€"}
_JSONLD = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)


@dataclass
class DjinniDetail:
    company: str | None
    years: float | None  # monthsOfExperience / 12
    remote: bool  # jobLocationType == "TELECOMMUTE"
    salary: str | None  # "$2500–3200" style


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
    url = (item.findtext("link") or "").strip()
    match = re.search(r"/jobs/(\d+)-", url)
    if not match:
        raise ValueError(f"no vacancy id in link {url!r}")
    published = parse_pub_date(item.findtext("pubDate"), url)
    category = next(
        (c.text.strip() for c in item.findall("category") if c.text and c.text.strip()), None)
    return Vacancy(
        source="djinni",
        id=f"djinni:{match.group(1)}",
        url=url,
        title=html_to_text(item.findtext("title") or ""),
        company=None,
        salary=None,
        location=None,
        published=published,
        description=html_to_text(item.findtext("description") or ""),
        category=category,
    )


def _find_job_posting(html_text: str) -> dict | None:
    for block in _JSONLD.findall(html_text):
        try:
            data = json.loads(block)
        except (ValueError, RecursionError):
            continue
        for obj in data if isinstance(data, list) else [data]:
            if isinstance(obj, dict) and obj.get("@type") == "JobPosting":
                return obj
    return None


def _number(value) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        as_float = float(value)
    except OverflowError:
        return None
    if not math.isfinite(as_float):
        return None
    return int(value) if as_float.is_integer() else value


def _salary(base) -> str | None:
    if not isinstance(base, dict):
        return None
    value = base.get("value")
    currency = base.get("currency")
    if not isinstance(value, dict) or not isinstance(currency, str) or not currency:
        return None
    low = _number(value.get("minValue"))
    high = _number(value.get("maxValue"))
    single = _number(value.get("value"))
    if low is not None and high is not None:
        amount = f"{low}–{high}"
    elif low is not None or high is not None:
        amount = str(low if low is not None else high)
    elif single is not None:
        amount = str(single)
    else:
        return None
    return _CURRENCY_SYMBOLS.get(currency, currency) + amount


def parse_detail(html_text: str) -> DjinniDetail | None:
    """Read JobPosting JSON-LD from a vacancy page. Never raises on bad content."""
    posting = _find_job_posting(html_text)
    if posting is None:
        return None
    org = posting.get("hiringOrganization")
    name = org.get("name") if isinstance(org, dict) else None
    company = name.strip() or None if isinstance(name, str) else None
    exp = posting.get("experienceRequirements")
    months = _number(exp.get("monthsOfExperience")) if isinstance(exp, dict) else None
    return DjinniDetail(
        company=company,
        years=months / 12 if months is not None else None,
        remote=posting.get("jobLocationType") == "TELECOMMUTE",
        salary=_salary(posting.get("baseSalary")),
    )


def apply_detail(v: Vacancy, d: DjinniDetail) -> None:
    if d.company is not None:
        v.company = d.company
    if d.years is not None:
        v.years = (d.years, d.years)
    if d.remote:
        v.location = "Remote"
    if d.salary is not None:
        v.salary = d.salary


def collect_feeds(fetch: Callable[[str], str]) -> tuple[list[Vacancy], list[str]]:
    merged: dict[str, Vacancy] = {}
    warnings: list[str] = []
    for name, url in DJINNI_FEEDS.items():
        skipped: list[str] = []
        try:
            items = parse_feed(fetch(url), skipped)
        except FetchError as e:
            warnings.append(f"Djinni: could not read feed {name} ({e})")
            continue
        except ParseError:
            warnings.append(f"Djinni: feed {name} is not valid RSS")
            continue
        if skipped:
            warnings.append(f"Djinni: feed {name} skipped {len(skipped)} malformed item(s)")
        elif not items:
            warnings.append(f"Djinni: feed {name} returned no items")
        for v in items:
            merged.setdefault(v.id, v)
    return list(merged.values()), warnings
