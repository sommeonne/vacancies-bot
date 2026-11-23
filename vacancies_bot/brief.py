import math
import re
from datetime import date
from html import escape, unescape

from vacancies_bot.classify import LEVEL_PATTERN
from vacancies_bot.dedupe import Card
from vacancies_bot.models import Classified, Level, Role

MAX_LEN = 4096
MAX_FIELD = 200  # longest title, company, location, salary or stack text
MAX_WARNING = 300
MAX_WARNINGS = 8
MAX_STACK = 5  # stack items shown on a card
TITLE = "QA vacancies"
YOUR_STACK = ("Playwright", "pytest", "TS", "JS", "Python")  # shown first on a card

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LEVEL_LABELS = {
    Level.MIDDLE: "Middle",
    Level.JUNIOR: "Junior",
    Level.MIXED: "mixed level",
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


def _stack(stack: list[str]) -> str:
    ordered = [s for s in stack if s in YOUR_STACK] + [s for s in stack if s not in YOUR_STACK]
    return _text(", ".join(ordered[:MAX_STACK]))


def _level(item: Classified) -> str:
    # a title like "Junior/Middle AQA" already names the level: do not repeat it
    if LEVEL_PATTERN.search(item.vacancy.title):
        return ""
    return _LEVEL_LABELS[item.level]


def _full_card(number: int, card: Card) -> str:
    """One short fact per line and no indents: Telegram wraps long lines to the left edge."""
    item = card.item
    vacancy = item.vacancy
    lines = [f"{number}. <b>{_text(vacancy.title)}</b>"]
    facts = " · ".join(p for p in (_text(vacancy.company or ""), _level(item), _years(vacancy.years)) if p)
    if facts:
        lines.append(facts)
    if vacancy.location:
        lines.append(f"📍 {_text(vacancy.location)}")
    if item.stack:
        lines.append(f"🛠 {_stack(item.stack)}")
    if vacancy.salary:
        lines.append(f"💰 {_text(vacancy.salary)}")
    lines.append(f"🔗 {_links(card.links)}")
    return "\n".join(lines)


def _other_card(card: Card) -> str:
    item = card.item
    vacancy = item.vacancy
    first = f"• <b>{_text(vacancy.title)}</b>"
    if vacancy.company:
        first += f" — {_text(vacancy.company)}"
    stack = _stack(item.stack) or "stack not stated"
    return f"{first}\n🛠 {stack} · {_links(card.links)}"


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


def render(
    cards: list[Card], counts: dict[str, int], warnings: list[str], day: date, title: str = TITLE
) -> list[str]:
    day_text = f"{_WEEKDAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"
    total = f"{len(cards)} new" if cards else "no new vacancies"
    warning_lines = [f"⚠️ {_text(w, MAX_WARNING)}" for w in warnings[:MAX_WARNINGS]]
    if len(warnings) > MAX_WARNINGS:
        warning_lines.append(f"⚠️ and {len(warnings) - MAX_WARNINGS} more warning(s)")
    header = "\n".join([f"🧪 {_text(title)} · {day_text} · {total}"] + warning_lines)

    stack = _newest_first([c for c in cards if c.item.stack_match])
    manual = _newest_first([c for c in cards if not c.item.stack_match and c.item.role == Role.MANUAL])
    other = _newest_first([c for c in cards if not c.item.stack_match and c.item.role != Role.MANUAL])

    blocks = [("", header)]
    number = 0
    for heading, section, short in (
        (f"🎯 <b>Your stack ({len(stack)})</b>", stack, False),
        (f"📝 <b>Manual QA ({len(manual)})</b>", manual, False),
        (f"📦 <b>Other stacks ({len(other)})</b>", other, True),
    ):
        for index, card in enumerate(section):
            if short:
                text = _other_card(card)
            else:
                number += 1
                text = _full_card(number, card)
            # a heading always stays in the same message as its first card
            blocks.append(("\n\n", f"{heading}\n\n{text}" if index == 0 else text))
    blocks.append(("\n\n", _footer(counts)))
    messages = _pack(blocks)
    if any(telegram_len(m) > MAX_LEN for m in messages):
        raise ValueError(f"brief part is longer than {MAX_LEN} characters")
    return messages
