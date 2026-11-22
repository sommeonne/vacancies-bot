import math

import pytest
from conftest import make_vacancy

from vacancies_bot.classify import (
    LEVEL_PATTERN,
    classify,
    detect_stack,
    is_stack_match,
    title_levels,
)
from vacancies_bot.models import Level, Reject, Role

INF = math.inf


@pytest.mark.parametrize("title, category, years, desc, reject, role, level", [
    ("Senior QA Automation Engineer",          None, None,     "", "senior_lead", None, None),
    ("QA Team Lead (VMS)",                     "QA", None,     "", "senior_lead", None, None),
    ("Head of QA",                             None, None,     "", "senior_lead", None, None),
    ("QA Manager",                             None, None,     "", "senior_lead", None, None),
    ("Старший QA-інженер з ручного тестування", None, None,    "", "senior_lead", None, None),
    ("Java SDET / Senior QA Automation Engineer", None, None,  "", "senior_lead", None, None),
    ("QA Director",                            None, None,     "", "senior_lead", None, None),
    ("Керівник відділу якості (QC)",           None, None,     "", "senior_lead", None, None),
    ("Сеньор QA",                              None, None,     "", "senior_lead", None, None),
    ("QA Trainee",                             None, None,     "", "trainee", None, None),
    ("Middle / Senior QA Engineer (Part-Time)", None, (3, 5),  "", None, "manual", "mixed"),
    ("Middle/Senior QA",                       None, (5, INF), "", "over_4_years", None, None),
    ("QA Engineer",                            None, (6, 6),   "", "over_4_years", None, None),
    ("Junior SDET",                            None, (6, 6),   "", "over_4_years", None, None),
    ("QA Automation Engineer (Middle)", "QA Automation", (2, 2), "Playwright TypeScript", None, "automation", "middle"),
    ("Strong Middle QA",                       None, None,     "", None, "manual", "middle"),
    ("Middle QA",                              None, (1, 1),   "", None, "manual", "middle"),
    ("Junior QA Manual",                       None, (0, 1),   "", "junior_manual", None, None),
    ("QA Engineer",                            None, (0, 1),   "", "junior_manual", None, None),
    ("Junior AQA",                             None, None,     "Java Selenium", None, "automation", "junior"),
    ("Junior SDET",                            None, (3, 3),   "", None, "sdet", "junior"),
    ("Junior QA Engineer",                     None, None,     "Playwright with Python", None, "automation", "junior"),
    ("Manual QA Engineer",                     "QA", (2, 2),   "", None, "manual", "middle"),
    ("QA Engineer",                            None, (1, 3),   "", None, "manual", "middle"),
    ("QA Engineer",                            None, None,     "", None, "manual", "unclear"),
    ("QA Specialist",               "QA Automation", None,     "", None, "automation", "unclear"),
    ("Junior/Middle AQA",                      None, (1, 3),   "pytest", None, "automation", "mixed"),
    ("Software Development Engineer in Test",  None, None,     "", None, "sdet", "unclear"),
])
def test_classify(title, category, years, desc, reject, role, level):
    c = classify(make_vacancy(title=title, category=category, years=years, description=desc))
    assert (c.reject or None) == (Reject(reject) if reject else None)
    if not reject:
        assert (c.role, c.level) == (Role(role), Level(level))


def test_detect_stack():
    assert detect_stack("We use Playwright with TypeScript and REST-assured") == ["Playwright", "REST-assured", "TS"]
    assert detect_stack("JavaScript and Cypress") == ["Cypress", "JS"]
    assert detect_stack("Playwright + TS, C#/.NET, golang") == ["Playwright", "TS", "C#", "Go"]
    assert detect_stack("tests and results, Go to market") == []


@pytest.mark.parametrize("stack, expected", [
    (["Playwright", "TS"], True), (["Playwright", "JS"], True), (["Playwright", "Python"], True),
    (["pytest"], True), (["Playwright", "Java"], False), (["Selenium", "Python"], False), ([], False),
])
def test_is_stack_match(stack, expected):
    assert is_stack_match(stack) is expected


def test_classified_carries_stack_and_match():
    c = classify(make_vacancy(title="Middle QA", years=(2, 2), description="Playwright, TypeScript"))
    assert c.stack == ["Playwright", "TS"]
    assert c.stack_match is True


def test_title_levels():
    assert title_levels("Junior/Middle AQA") == {"junior", "middle"}
    assert title_levels("Middle+ QA") == {"middle"}
    assert title_levels("QA mid-level") == {"middle"}
    assert title_levels("Провідний QA, сеньйор") == {"senior"}
    assert title_levels("Leading QA at Midnight") == set()


def test_level_pattern_strips_whole_words_only():
    assert LEVEL_PATTERN.sub("", "Middle/Senior QA").strip() == "/ QA"
    assert LEVEL_PATTERN.sub("", "Leading QA at midnight") == "Leading QA at midnight"
    assert LEVEL_PATTERN.sub("", "Strong mid-level QA") == "Strong  QA"
