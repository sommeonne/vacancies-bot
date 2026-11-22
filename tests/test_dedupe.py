import pytest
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


def test_empty_normalized_title_has_no_key_and_is_never_merged():
    a = make_classified(source="dou", title="Senior/Middle", company="Foo")
    b = make_classified(source="djinni", title="Middle", company="Foo")
    assert card_key(a) is None
    assert len(build_cards([a, b], {"foo|": "2026-11-10"})[0]) == 2


def test_dissimilar_titles_at_one_company_stay_separate():
    a = make_classified(source="dou", title="QA Engineer", company="Foo")
    b = make_classified(source="djinni", title="Automation QA Lead Engineer for Payments", company="Foo")
    assert len(build_cards([a, b], {})[0]) == 2


def test_near_titles_merge_across_sites():
    a = make_classified(source="dou", title="QA Engineer", company="Foo")
    b = make_classified(source="djinni", title="QA Engineers", company="Foo")
    cards, duplicates, _ = build_cards([a, b], {})
    assert len(cards) == 1 and duplicates == 1


def test_same_site_items_do_not_merge():
    a = make_classified(source="djinni", title="QA Engineer", company="Foo")
    b = make_classified(source="djinni", title="QA Engineer", company="Foo")
    cards, duplicates, reposts = build_cards([a, b], {})
    assert (len(cards), duplicates, reposts) == (2, 0, 0)


def test_second_item_from_same_site_does_not_join_a_merged_group():
    dou = make_classified(source="dou", title="QA Engineer", company="Foo")
    dj1 = make_classified(source="djinni", title="QA Engineer", company="Foo")
    dj2 = make_classified(source="djinni", title="QA Engineer", company="Foo")
    cards, duplicates, _ = build_cards([dou, dj1, dj2], {})
    assert len(cards) == 2 and duplicates == 1
    assert [label for label, _ in cards[0].links] == ["DOU", "Djinni"]
    assert [label for label, _ in cards[1].links] == ["Djinni"]


def test_same_site_repost_is_still_counted():
    a = make_classified(source="djinni", title="QA Engineer", company="Foo")
    assert build_cards([a], {"foo|qa engineer": "2026-11-10"})[2] == 1


def test_plus_and_hash_are_kept_in_titles():
    assert norm_title("C# QA") == "c# qa"
    a = make_classified(source="dou", title="C# QA", company="Foo")
    b = make_classified(source="djinni", title="C++ QA", company="Foo")
    assert len(build_cards([a, b], {})[0]) == 2


def test_make_classified_rejects_unknown_keyword():
    with pytest.raises(TypeError):
        make_classified(stak=["Python"])


def test_card_keys_hold_every_merged_member_key():
    dou = make_classified(source="dou", title="QA Engineer", company="Acme")
    dj = make_classified(source="djinni", title="QA Engineers", company="Acme")
    (card,), _, _ = build_cards([dou, dj], {})
    assert sorted(card.keys) == ["acme|qa engineer", "acme|qa engineers"]
