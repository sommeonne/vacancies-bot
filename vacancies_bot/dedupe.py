import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from vacancies_bot.classify import LEVEL_PATTERN
from vacancies_bot.models import Classified

SIMILARITY = 0.85
SITE_LABELS = {"dou": "DOU", "djinni": "Djinni"}
SITE_ORDER = {"dou": 0, "djinni": 1}

_LEGAL_FORMS = {"inc", "llc", "ltd", "gmbh", "corp", "co", "тов", "фоп", "пп", "ат"}
_NON_WORD = re.compile(r"[^\w+#]+")


@dataclass
class Card:
    item: Classified  # the item whose data the card shows
    links: list[tuple[str, str]]  # ("DOU", url), ("Djinni", url); DOU first
    keys: list[str] = field(default_factory=list)  # card_key of every merged member that has one


def _words(text: str) -> list[str]:
    return _NON_WORD.sub(" ", text.lower()).split()


def norm_company(name: str) -> str:
    return " ".join(w for w in _words(name) if w not in _LEGAL_FORMS)


def norm_title(title: str) -> str:
    return " ".join(_words(LEVEL_PATTERN.sub(" ", title)))


def card_key(c: Classified) -> str | None:
    company = norm_company(c.vacancy.company) if c.vacancy.company else ""
    title = norm_title(c.vacancy.title)
    if not company or not title:
        return None
    return f"{company}|{title}"


def _filled(c: Classified) -> int:
    v = c.vacancy
    return sum(x is not None for x in (v.salary, v.years, v.location))


def _best(group: list[Classified]) -> Classified:
    return min(group, key=lambda c: (-_filled(c), c.vacancy.published))


def build_cards(
    items: list[Classified], shown_keys: dict[str, str]
) -> tuple[list[Card], int, int]:
    reposts = 0
    # each group: [company, title, members]
    groups: list[tuple[str, list[str], list[Classified]]] = []
    for item in items:
        key = card_key(item)
        if key is not None and key in shown_keys:
            reposts += 1
            continue
        if key is None:
            groups.append(("", [], [item]))
            continue
        company, title = key.split("|", 1)
        for g_company, titles, members in groups:
            if (
                g_company == company
                and all(m.vacancy.source != item.vacancy.source for m in members)
                and any(SequenceMatcher(None, title, t).ratio() >= SIMILARITY for t in titles)
            ):
                titles.append(title)
                members.append(item)
                break
        else:
            groups.append((company, [title], [item]))

    cards = []
    duplicates = 0
    for _, _, members in groups:
        duplicates += len(members) - 1
        links = sorted(
            ((SITE_LABELS[m.vacancy.source], m.vacancy.url, SITE_ORDER[m.vacancy.source]) for m in members),
            key=lambda link: link[2],
        )
        keys = [k for k in (card_key(m) for m in members) if k is not None]
        cards.append(Card(item=_best(members), links=[(label, url) for label, url, _ in links], keys=keys))
    return cards, duplicates, reposts
