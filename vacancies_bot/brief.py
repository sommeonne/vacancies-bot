import math
import re
from datetime import date
from html import escape, unescape

from vacancies_bot.dedupe import Card
from vacancies_bot.models import Level, Role

MAX_LEN = 4096
MAX_FIELD = 200  # longest title, company, location, salary or stack text
MAX_WARNING = 300
MAX_WARNINGS = 8

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LEVEL_LABELS = {
    Level.MIDDLE: "Middle",
    Level.JUNIOR: "Junior",
    Level.MIXED: "[mixed]",
    Level.UNCLEAR: "level unclear",
}
_FOOTER_LABELS = (
    ("senior_lead", "senior/lead"),
    ("junior_manual", "junior manual"),
    ("over_4_years", "over 4 yrs"),
    ("trainee", "trainee/intern"),
    ("duplicates", "duplicates"),
    ("reposts", "reposts"),
)


_TAG = re.compile(r"<[^>]*>")


def telegram_len(html_text: str) -> int:
    """Length Telegram counts for a message: tags removed, entities decoded, UTF-16 code units."""
    plain = unescape(_TAG.sub("", html_text))
    return len(plain.encode("utf-16-le")) // 2


def _text(value: str, limit: int = MAX_FIELD) -> str:
    if len(value) > limit:
        value = value[: limit - 1] + "…"
    return escape(value, quote=False)


def _num(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


def _years(years: tuple[float, float] | None) -> str:
    if years is None:
        return ""
    low, high = years
    if math.isinf(high):
        return f"{_num(low)}+ yrs"
    if low == high:
        return f"{_num(low)} yrs"
    return f"{_num(low)}–{_num(high)} yrs"


def _links(links: list[tuple[str, str]]) -> str:
    return " · ".join(f'<a href="{escape(url, quote=True)}">{_text(label)}</a>' for label, url in links)


def _full_card(number: int, card: Card) -> str:
    item = card.item
    vacancy = item.vacancy
    first = f"{number}. <b>{_text(vacancy.title)}</b>"
    if vacancy.company:
        first += f" — {_text(vacancy.company)}"
    first += f" · {_LEVEL_LABELS[item.level]}"
    parts = [
        _text(vacancy.location or ""),
        _years(vacancy.years),
        _text(", ".join(item.stack[:4])),
        _text(vacancy.salary or ""),
    ]
    details = " · ".join(p for p in parts if p)
    lines = [first]
    if details:
        lines.append(f"   {details}")
    lines.append(f"   {_links(card.links)}")
    return "\n".join(lines)


def _other_card(card: Card) -> str:
    item = card.item
    vacancy = item.vacancy
    stack = _text(", ".join(item.stack[:4])) or "stack not stated"
    line = f"· {_text(vacancy.title)} ({stack})"
    if vacancy.company:
        line += f" — {_text(vacancy.company)}"
    return f"{line} · {_links(card.links)}"


def _newest_first(cards: list[Card]) -> list[Card]:
    return sorted(cards, key=lambda c: c.item.vacancy.published, reverse=True)


def _footer(counts: dict[str, int]) -> str:
    parts = [f"{counts[key]} {label}" for key, label in _FOOTER_LABELS if counts.get(key, 0)]
    return "Filtered out: " + (" · ".join(parts) if parts else "none")


def _pack(blocks: list[tuple[str, str]]) -> list[str]:
    """Pack (separator, text) blocks greedily; the separator is dropped at a message start."""
    messages: list[str] = []
    current = ""
    for separator, block in blocks:
        if current and len(current) + len(separator) + len(block) <= MAX_LEN:
            current += separator + block
        else:
            if current:
                messages.append(current)
            current = block
    messages.append(current)
    return messages


def render(cards: list[Card], counts: dict[str, int], warnings: list[str], day: date) -> list[str]:
    day_text = f"{_WEEKDAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"
    total = f"{len(cards)} new" if cards else "no new vacancies"
    warning_lines = [f"⚠️ {_text(w, MAX_WARNING)}" for w in warnings[:MAX_WARNINGS]]
    if len(warnings) > MAX_WARNINGS:
        warning_lines.append(f"⚠️ and {len(warnings) - MAX_WARNINGS} more warning(s)")
    header = "\n".join([f"🧪 QA vacancies · {day_text} · {total}"] + warning_lines)

    stack = _newest_first([c for c in cards if c.item.stack_match])
    manual = _newest_first([c for c in cards if not c.item.stack_match and c.item.role == Role.MANUAL])
    other = _newest_first([c for c in cards if not c.item.stack_match and c.item.role != Role.MANUAL])

    blocks = [("", header)]
    number = 0
    for title, section, formatter in (
        ("<b>Your stack</b>", stack, None),
        ("<b>Manual QA</b>", manual, None),
        (f"<b>Other stacks ({len(other)})</b>", other, _other_card),
    ):
        for index, card in enumerate(section):
            if formatter is None:
                number += 1
                text = _full_card(number, card)
            else:
                text = formatter(card)
            if index == 0:
                blocks.append(("\n\n", f"{title}\n{text}"))
            else:
                # other-stack lines are consecutive; full cards have a blank line between them
                blocks.append(("\n\n" if formatter is None else "\n", text))
    blocks.append(("\n\n", _footer(counts)))
    messages = _pack(blocks)
    if any(telegram_len(m) > MAX_LEN for m in messages):
        raise ValueError(f"brief part is longer than {MAX_LEN} characters")
    return messages
