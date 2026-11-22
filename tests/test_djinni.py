from datetime import datetime, timedelta, timezone

import pytest
from conftest import read_fixture

from vacancies_bot.http import FetchError
from vacancies_bot.sources import ParseError
from vacancies_bot.sources.djinni import (
    DJINNI_FEEDS, DjinniDetail, apply_detail, collect_feeds, parse_detail, parse_feed)


def test_parse_feed_small_fixture():
    (v,) = parse_feed(read_fixture("djinni_small.xml"))
    assert (v.source, v.id, v.url) == ("djinni", "djinni:859264", "https://djinni.co/jobs/859264-qa-automation-engineer-middle/")
    assert (v.title, v.category, v.company, v.years) == ("QA Automation Engineer (Middle)", "QA Automation", None, None)
    assert v.description == "TypeScript & Playwright"
    assert v.published == datetime(2026, 11, 22, 12, 0, 45, tzinfo=timezone(timedelta(hours=2)))

def test_parse_detail():
    assert parse_detail(read_fixture("djinni_detail.html")) == DjinniDetail("Upwind", 2.0, True, None)

def test_parse_detail_salary():
    html = read_fixture("djinni_detail.html").replace('"baseSalary":null',
        '"baseSalary":{"@type":"MonetaryAmount","currency":"USD","value":{"@type":"QuantitativeValue","minValue":2500,"maxValue":3200}}')
    assert parse_detail(html).salary == "$2500–3200"

def test_parse_detail_without_jsonld():
    assert parse_detail("<html><body>no data</body></html>") is None
    assert parse_detail('<script type="application/ld+json">{"@type":"Organization"}</script>') is None

def _detail_with(payload: str) -> str:
    return f'<script type="application/ld+json">{payload}</script>'

def test_parse_detail_garbage_json_is_none():
    assert parse_detail(_detail_with("{not json")) is None

def test_parse_detail_skips_bad_block_and_uses_next():
    html = _detail_with("{bad") + _detail_with('{"@type":"JobPosting","hiringOrganization":{"name":"Acme"}}')
    assert parse_detail(html) == DjinniDetail("Acme", None, False, None)

@pytest.mark.parametrize("payload", [
    '[1, 2]',
    '{"@type":"JobPosting","hiringOrganization":"Acme","experienceRequirements":5,"baseSalary":"lots"}',
    '{"@type":"JobPosting","hiringOrganization":{"name":7},"experienceRequirements":{"monthsOfExperience":"x"}}',
    '{"@type":"JobPosting","baseSalary":{"currency":"USD","value":[1]}}',
    '{"@type":"JobPosting","baseSalary":{"currency":"USD","value":{"minValue":"a","maxValue":null}}}',
    '{"@type":"JobPosting","baseSalary":{"currency":null,"value":{"minValue":1}}}',
])
def test_parse_detail_unexpected_shapes_never_raise(payload):
    d = parse_detail(_detail_with(payload))
    assert d is None or isinstance(d, DjinniDetail)

def test_parse_detail_list_of_jsonld_objects():
    html = _detail_with('[{"@type":"Organization"},{"@type":"JobPosting","hiringOrganization":{"name":"Acme"}}]')
    assert parse_detail(html).company == "Acme"

def test_parse_detail_salary_forms():
    def salary(base):
        import json
        return parse_detail(_detail_with(json.dumps({"@type": "JobPosting", "baseSalary": base}))).salary
    assert salary({"currency": "EUR", "value": {"minValue": 1000, "maxValue": 2000}}) == "€1000–2000"
    assert salary({"currency": "PLN", "value": {"value": 5000}}) == "PLN5000"
    assert salary({"currency": "USD", "value": {"minValue": 1500}}) == "$1500"
    assert salary({"currency": "USD", "value": {"minValue": 2500.0, "maxValue": 3200.0}}) == "$2500–3200"

def test_apply_detail():
    (v,) = parse_feed(read_fixture("djinni_small.xml"))
    apply_detail(v, DjinniDetail("Upwind", 2.0, True, "$2500–3200"))
    assert (v.company, v.years, v.location, v.salary) == ("Upwind", (2.0, 2.0), "Remote", "$2500–3200")

def test_collect_feeds_reports_error():
    def fake_fetch(url):
        if url == DJINNI_FEEDS["QA"]: raise FetchError("HTTP 403")
        return read_fixture("djinni_small.xml")
    vacancies, warnings = collect_feeds(fake_fetch)
    assert [v.id for v in vacancies] == ["djinni:859264"]
    assert warnings == ["Djinni: could not read feed QA (HTTP 403)"]

def test_collect_feeds_dedupes_across_feeds():
    vacancies, warnings = collect_feeds(lambda url: read_fixture("djinni_small.xml"))
    assert len(vacancies) == 1 and warnings == []

def test_collect_feeds_reports_invalid_xml_and_empty():
    def fake_fetch(url):
        return "<rss><channel>" if url == DJINNI_FEEDS["QA"] else _feed()
    _, warnings = collect_feeds(fake_fetch)
    assert warnings == ["Djinni: feed QA is not valid RSS", "Djinni: feed QA Automation returned no items"]


def _feed(*items: str) -> str:
    return '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>' + "".join(items) + "</channel></rss>"

_GOOD = ("<item><title>QA</title><link>https://djinni.co/jobs/1-qa/</link><description>d</description>"
         "<pubDate>Sat, 21 Nov 2026 10:00:00 +0200</pubDate><category>QA</category></item>")
_NO_LINK = "<item><title>QA</title><pubDate>Sat, 21 Nov 2026 10:00:00 +0200</pubDate></item>"
_NO_DATE = "<item><title>QA</title><link>https://djinni.co/jobs/2-qa/</link></item>"

def test_parse_feed_invalid_xml_raises():
    with pytest.raises(ParseError):
        parse_feed("<rss><channel>")

def test_parse_feed_skips_malformed_items_and_reports():
    skipped = []
    result = parse_feed(_feed(_NO_LINK, _GOOD, _NO_DATE), skipped)
    assert [v.id for v in result] == ["djinni:1"]
    assert len(skipped) == 2

def test_parse_feed_without_skipped_arg_still_skips():
    assert [v.id for v in parse_feed(_feed(_NO_LINK, _GOOD))] == ["djinni:1"]

def test_parse_feed_naive_date_becomes_utc():
    (v,) = parse_feed(_feed(_GOOD.replace("+0200", "-0000")))
    assert v.published == datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)

def test_collect_feeds_reports_malformed_items_and_keeps_good_ones():
    def fake_fetch(url):
        return _feed(_GOOD, _NO_LINK) if url == DJINNI_FEEDS["QA"] else _feed(_GOOD)
    vacancies, warnings = collect_feeds(fake_fetch)
    assert [v.id for v in vacancies] == ["djinni:1"]
    assert warnings == ["Djinni: feed QA skipped 1 malformed item(s)"]


def test_parse_detail_nan_months_is_ignored():
    html = _detail_with('{"@type":"JobPosting","experienceRequirements":{"monthsOfExperience":NaN}}')
    assert parse_detail(html).years is None


def test_parse_detail_huge_integer_is_ignored():
    html = _detail_with('{"@type":"JobPosting","experienceRequirements":{"monthsOfExperience":' + "9" * 400 + "}}")
    assert parse_detail(html).years is None


def test_parse_detail_deeply_nested_json_is_none():
    assert parse_detail(_detail_with("[" * 100000)) is None
