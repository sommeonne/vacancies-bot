import math
from datetime import datetime, timedelta, timezone

import pytest
from conftest import make_vacancy, read_fixture

from vacancies_bot.http import FetchError
from vacancies_bot.sources import ParseError
from vacancies_bot.sources.dou import DOU_FEEDS, collect, merge_buckets, parse_feed, parse_title


def test_parse_title_cities_and_remote():
    assert parse_title("Junior/Middle AQA в Sombra, Київ, Львів, віддалено") == (
        "Junior/Middle AQA", "Sombra", None, "Київ, Львів, remote")

def test_parse_title_salary_and_abroad():
    assert parse_title("Senior Test Engineer (SDET) в MoonAgency, $6000–7000, за кордоном, віддалено") == (
        "Senior Test Engineer (SDET)", "MoonAgency", "$6000–7000", "abroad, remote")

def test_parse_title_without_company():
    assert parse_title("QA Engineer") == ("QA Engineer", None, None, None)

def test_parse_title_double_escaped():
    assert parse_title("QA Automation Lead (API &amp; MCP) в Codeminders, за кордоном")[:2] == (
        "QA Automation Lead (API & MCP)", "Codeminders")

def test_parse_feed_small_fixture():
    a, b = parse_feed(read_fixture("dou_small.xml"))
    assert (a.source, a.id, a.url) == ("dou", "dou:376288", "https://jobs.dou.ua/companies/sombra/vacancies/376288/")
    assert (a.title, a.company, a.location) == ("Junior/Middle AQA", "Sombra", "Київ, Львів, remote")
    assert a.description == "Python automation with Playwright & pytest"
    assert a.published == datetime(2026, 11, 20, 23, 40, 52, tzinfo=timezone(timedelta(hours=2)))
    assert (b.title, b.salary, b.location) == ("QA Automation Lead (API & MCP)", "$6000–7000", "abroad")

def test_parse_feed_invalid_xml_raises():
    with pytest.raises(ParseError):
        parse_feed("<rss><channel>")

def test_merge_buckets_sets_years():
    v = lambda: make_vacancy(id="dou:1")
    merged = merge_buckets({"all": [v(), make_vacancy(id="dou:2"), make_vacancy(id="dou:3")],
                            "1-3": [v()], "3-5": [v()], "5plus": [make_vacancy(id="dou:3")]})
    by_id = {x.id: x for x in merged}
    assert by_id["dou:1"].years == (1, 5)
    assert by_id["dou:2"].years is None
    assert by_id["dou:3"].years == (5, math.inf)

def test_collect_reports_http_error_and_empty_feed():
    empty = '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'
    def fake_fetch(url):
        if url == DOU_FEEDS["5plus"]: raise FetchError("HTTP 403")
        if url == DOU_FEEDS["0-1"]: return empty
        return read_fixture("dou_small.xml")
    vacancies, warnings = collect(fake_fetch)
    assert {v.id for v in vacancies} == {"dou:376288", "dou:376100"}
    assert warnings == ["DOU: feed exp=0-1 returned no items",
                        "DOU: could not read feed exp=5plus (HTTP 403)"]
