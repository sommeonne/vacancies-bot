from datetime import datetime, timedelta, timezone
from pathlib import Path

import itertools
from dataclasses import fields

from vacancies_bot.dedupe import Card
from vacancies_bot.models import Classified, Level, Reject, Role, Vacancy

FIXTURES = Path(__file__).parent / "fixtures"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_vacancy(**overrides) -> Vacancy:
    fields = dict(
        source="dou",
        id="dou:1",
        url="https://jobs.dou.ua/companies/foo/vacancies/1/",
        title="QA Engineer",
        company="Foo",
        salary=None,
        location=None,
        published=datetime(2026, 11, 22, 9, 0, tzinfo=timezone(timedelta(hours=2))),
        description="",
    )
    fields.update(overrides)
    return Vacancy(**fields)


_counters: dict[str, itertools.count] = {}


def make_classified(**overrides) -> Classified:
    vacancy_fields = {f.name for f in fields(Vacancy)}
    unknown = set(overrides) - vacancy_fields - {"role", "level", "stack", "stack_match", "reject"}
    if unknown:
        raise TypeError(f"unknown make_classified arguments: {sorted(unknown)}")
    vacancy_args = {k: v for k, v in overrides.items() if k in vacancy_fields}
    if "id" not in vacancy_args:
        source = vacancy_args.get("source", "dou")
        n = next(_counters.setdefault(source, itertools.count(1)))
        vacancy_args["id"] = f"{source}:{n}"
        vacancy_args.setdefault("url", f"https://example.com/{source}/{n}/")
    reject = overrides.get("reject")
    return Classified(
        vacancy=make_vacancy(**vacancy_args),
        role=Role(overrides.get("role", Role.MANUAL)),
        level=Level(overrides.get("level", Level.MIDDLE)),
        stack=overrides.get("stack", []),
        stack_match=overrides.get("stack_match", False),
        reject=None if reject is None else Reject(reject),
    )


def card(**overrides) -> Card:
    links = overrides.pop("links", [("DOU", "https://jobs.dou.ua/companies/x/vacancies/1/")])
    return Card(item=make_classified(**overrides), links=links)
