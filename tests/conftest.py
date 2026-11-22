from datetime import datetime, timedelta, timezone
from pathlib import Path

from vacancies_bot.models import Vacancy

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
