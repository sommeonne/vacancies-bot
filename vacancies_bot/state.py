import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from vacancies_bot.models import Classified, Level, Reject, Role, Vacancy

SEEN_DAYS = 60
SHOWN_KEYS_DAYS = 30


class StateError(Exception):
    pass


@dataclass
class State:
    seen: dict[str, str] = field(default_factory=dict)  # vacancy id -> first-seen ISO date
    pending: list[Classified] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)  # Reject values + "duplicates" + "reposts"
    warnings: list[str] = field(default_factory=list)  # unique, in arrival order
    shown_keys: dict[str, str] = field(default_factory=dict)  # card key -> ISO date shown
    last_brief_date: str | None = None  # Kyiv ISO date
    last_new: dict[str, str] = field(default_factory=dict)  # source -> Kyiv ISO date of last run with a new ID


def _years_to_json(years: tuple[float, float] | None) -> list | None:
    if years is None:
        return None
    low, high = years
    return [low, None if math.isinf(high) else high]


def _years_from_json(raw: list | None) -> tuple[float, float] | None:
    if raw is None:
        return None
    low, high = raw
    return (low, math.inf if high is None else high)


def _classified_to_json(item: Classified) -> dict:
    v = item.vacancy
    return {
        "vacancy": {
            "source": v.source,
            "id": v.id,
            "url": v.url,
            "title": v.title,
            "company": v.company,
            "salary": v.salary,
            "location": v.location,
            "published": v.published.isoformat(),
            "description": v.description,
            "category": v.category,
            "years": _years_to_json(v.years),
        },
        "role": item.role.value,
        "level": item.level.value,
        "stack": list(item.stack),
        "stack_match": item.stack_match,
        "reject": None if item.reject is None else item.reject.value,
    }


def _classified_from_json(raw: dict) -> Classified:
    v = dict(raw["vacancy"])
    v["published"] = datetime.fromisoformat(v["published"])
    v["years"] = _years_from_json(v.get("years"))
    reject = raw["reject"]
    return Classified(
        vacancy=Vacancy(**v),
        role=Role(raw["role"]),
        level=Level(raw["level"]),
        stack=list(raw["stack"]),
        stack_match=raw["stack_match"],
        reject=None if reject is None else Reject(reject),
    )


def load(path: Path) -> State:
    if not path.exists():
        return State()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return State(
            seen=dict(raw["seen"]),
            pending=[_classified_from_json(c) for c in raw["pending"]],
            counts=dict(raw["counts"]),
            warnings=list(raw["warnings"]),
            shown_keys=dict(raw["shown_keys"]),
            last_brief_date=raw["last_brief_date"],
            last_new=dict(raw.get("last_new", {})),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise StateError(f"cannot read state file {path}: {type(exc).__name__}: {exc}") from exc


def save(state: State, path: Path) -> None:
    data = {
        "seen": state.seen,
        "pending": [_classified_to_json(c) for c in state.pending],
        "counts": state.counts,
        "warnings": state.warnings,
        "shown_keys": state.shown_keys,
        "last_brief_date": state.last_brief_date,
        "last_new": state.last_new,
    }
    text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def prune(state: State, today: date) -> None:
    seen_cutoff = (today - timedelta(days=SEEN_DAYS)).isoformat()
    shown_cutoff = (today - timedelta(days=SHOWN_KEYS_DAYS)).isoformat()
    state.seen = {k: d for k, d in state.seen.items() if d >= seen_cutoff}
    state.shown_keys = {k: d for k, d in state.shown_keys.items() if d >= shown_cutoff}
