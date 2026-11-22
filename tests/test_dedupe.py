from conftest import make_classified

from vacancies_bot.dedupe import build_cards, card_key, norm_company, norm_title
from vacancies_bot.models import Level, Reject, Role


def test_norm_company():
    assert norm_company("SoftServe Inc.") == "softserve"
    assert norm_company("ТОВ «Ромашка»") == "ромашка"


def test_norm_title_drops_level_words_and_punctuation():
    assert norm_title("Middle QA Automation Engineer (Remote)") == "qa automation engineer remote"


def test_card_key():
    c = make_classified(title="Middle QA Engineer", company="Foo Ltd")
    assert card_key(c) == "foo|qa engineer"
    assert card_key(make_classified(company=None)) is None


def test_same_vacancy_on_both_sites_becomes_one_card():
    dou = make_classified(source="dou", title="QA Automation Engineer", company="All Right", salary="$2500–3200")
    dj = make_classified(source="djinni", title="QA Automation Engineer (Middle)", company="All Right")
    cards, duplicates, reposts = build_cards([dj, dou], {})
    assert len(cards) == 1 and (duplicates, reposts) == (1, 0)
    assert [label for label, _ in cards[0].links] == ["DOU", "Djinni"]
    assert cards[0].item is dou                        # more fields filled → shown


def test_different_companies_stay_separate():
    a = make_classified(title="QA Engineer", company="Foo")
    b = make_classified(title="QA Engineer", company="Bar")
    assert len(build_cards([a, b], {})[0]) == 2


def test_unknown_company_is_never_merged():
    a = make_classified(source="dou", title="QA Engineer", company=None)
    b = make_classified(source="djinni", title="QA Engineer", company=None)
    assert len(build_cards([a, b], {})[0]) == 2


def test_repost_within_30_days_is_hidden():
    a = make_classified(title="QA Engineer", company="Foo")
    cards, duplicates, reposts = build_cards([a], {"foo|qa engineer": "2026-11-10"})
    assert (cards, duplicates, reposts) == ([], 0, 1)


def test_make_classified_ids_are_unique_and_coerced():
    a, b = make_classified(), make_classified(role="sdet", level="junior", reject="trainee")
    assert a.vacancy.id != b.vacancy.id
    assert b.role is Role.SDET and b.level is Level.JUNIOR and b.reject is Reject.TRAINEE
