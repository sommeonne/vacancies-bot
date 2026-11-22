from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


@dataclass
class Vacancy:
    source: str  # "dou" | "djinni"
    id: str  # "dou:376288" | "djinni:859264"
    url: str  # canonical, no query string
    title: str
    company: str | None
    salary: str | None
    location: str | None
    published: datetime  # timezone-aware
    description: str  # plain text
    category: str | None = None  # Djinni item category: "QA" | "QA Automation"
    years: tuple[float, float] | None = None  # required experience; max may be math.inf


class Role(StrEnum):
    MANUAL = "manual"
    AUTOMATION = "automation"
    SDET = "sdet"


class Level(StrEnum):
    JUNIOR = "junior"
    MIDDLE = "middle"
    MIXED = "mixed"
    UNCLEAR = "unclear"


class Reject(StrEnum):
    TRAINEE = "trainee"
    SENIOR_LEAD = "senior_lead"
    OVER_4_YEARS = "over_4_years"
    JUNIOR_MANUAL = "junior_manual"


@dataclass
class Classified:
    vacancy: Vacancy
    role: Role
    level: Level
    stack: list[str]  # all detected, fixed order
    stack_match: bool
    reject: Reject | None  # None = accepted
