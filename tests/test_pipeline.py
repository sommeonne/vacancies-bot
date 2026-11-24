import copy
from datetime import UTC, datetime

import pytest

from conftest import make_classified, read_fixture
from vacancies_bot.http import FetchError
from vacancies_bot.pipeline import collect, run, send_brief, should_send_brief
from vacancies_bot.sources.dou import DOU_FEEDS
from vacancies_bot.sources.djinni import DJINNI_FEEDS
from vacancies_bot.state import State, load
from vacancies_bot.telegram import TelegramError

EMPTY_RSS = '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'


def _briefs(sent: list[str]) -> list[str]:
    """The brief messages only, without run reports (test fixtures have empty feeds, which are reported)."""
    return [m for m in sent if m.startswith("🧪")]


class FakeFetch:
    def __init__(self):
        self.urls: list[str] = []
        self.kwargs: list[dict] = []
        self.overrides: dict[str, str] = {}
        self.failures: list[tuple[str, Exception]] = []
        self.mapping = {
            DOU_FEEDS["all"]: read_fixture("dou_small.xml"),
            DOU_FEEDS["1-3"]: read_fixture("dou_small.xml"),
            DOU_FEEDS["0-1"]: EMPTY_RSS,
            DOU_FEEDS["3-5"]: EMPTY_RSS,
            DOU_FEEDS["5plus"]: EMPTY_RSS,
            DJINNI_FEEDS["QA"]: read_fixture("djinni_small.xml"),
            DJINNI_FEEDS["QA Automation"]: read_fixture("djinni_small.xml"),
        }

    def requested(self, url: str) -> bool:
        return url in self.urls

    def override(self, url: str, text: str) -> None:
        self.overrides[url] = text

    def fail_prefix(self, prefix: str, exc: Exception) -> None:
        self.failures.append((prefix, exc))

    def __call__(self, url: str, **kwargs) -> str:
        self.urls.append(url)
        self.kwargs.append(kwargs)
        for prefix, exc in self.failures:
            if url.startswith(prefix):
                raise exc
        if url in self.overrides:
            return self.overrides[url]
        if url in self.mapping:
            return self.mapping[url]
        if url.startswith("https://djinni.co/jobs/"):
            return read_fixture("djinni_detail.html")
        raise AssertionError(f"unexpected URL {url}")


@pytest.fixture
def fake_fetch():
    return FakeFetch()


@pytest.mark.parametrize("now_utc, last, expected", [
    (datetime(2026, 1, 15, 6, 30, tzinfo=UTC), None, False),          # 08:30 Kyiv (winter, UTC+2)
    (datetime(2026, 1, 15, 7, 5, tzinfo=UTC), None, True),            # 09:05 Kyiv
    (datetime(2026, 7, 15, 6, 5, tzinfo=UTC), None, True),            # 09:05 Kyiv (summer, UTC+3)
    (datetime(2026, 1, 15, 7, 5, tzinfo=UTC), "2026-01-15", False),   # already sent today
    (datetime(2026, 1, 15, 22, 30, tzinfo=UTC), "2026-01-15", False), # 00:30 Kyiv Jan 16, before 09:00
    (datetime(2026, 1, 16, 12, 0, tzinfo=UTC), "2026-01-15", True),   # late run next day
])
def test_should_send_brief(now_utc, last, expected):
    assert should_send_brief(now_utc, last) is expected


NOW = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


def test_collect_adds_new_items_once(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    first = [c.vacancy.id for c in s.pending]
    assert "djinni:859264" in first and "dou:376288" in first
    assert s.counts == {"senior_lead": 1}                   # the Codeminders lead
    collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert [c.vacancy.id for c in s.pending] == first


def test_collect_fetches_detail_only_for_accepted_djinni_items(fake_fetch):
    collect(State(), fake_fetch, NOW, sleep=lambda x: None)
    assert fake_fetch.requested("https://djinni.co/jobs/859264-qa-automation-engineer-middle/")


def test_collect_skips_old_items(fake_fetch):
    s = State(); collect(s, fake_fetch, datetime(2026, 11, 30, tzinfo=UTC), sleep=lambda x: None)
    assert s.pending == [] and "dou:376288" in s.seen


def test_collect_continues_when_djinni_is_down(fake_fetch):
    fake_fetch.fail_prefix("https://djinni.co/", FetchError("HTTP 403"))
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert any(c.vacancy.source == "dou" for c in s.pending)
    assert "Djinni: could not read feed QA (HTTP 403)" in s.warnings


def test_collect_keeps_vacancy_when_detail_has_no_jsonld(fake_fetch):
    fake_fetch.override("https://djinni.co/jobs/859264-qa-automation-engineer-middle/", "<html></html>")
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert any(c.vacancy.id == "djinni:859264" and c.vacancy.company is None for c in s.pending)
    assert "Djinni: 1 vacancy page(s) could not be read" in s.warnings


def test_collect_waits_between_detail_pages(fake_fetch):
    item = ("<item><title>QA Automation Engineer (Middle)</title><link>https://djinni.co/jobs/{n}-qa/</link>"
            "<description>&lt;p&gt;Playwright&lt;/p&gt;</description><pubDate>Sun, 22 Nov 2026 12:00:45 +0200</pubDate>"
            "<guid>https://djinni.co/jobs/{n}-qa/</guid><category>QA Automation</category></item>")
    feed = ('<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
            + item.format(n=1) + item.format(n=2) + "</channel></rss>")
    fake_fetch.mapping[DJINNI_FEEDS["QA"]] = feed
    fake_fetch.mapping[DJINNI_FEEDS["QA Automation"]] = feed
    pauses = []
    collect(State(), fake_fetch, NOW, sleep=pauses.append)
    assert fake_fetch.requested("https://djinni.co/jobs/1-qa/") and fake_fetch.requested("https://djinni.co/jobs/2-qa/")
    assert pauses == [1.0]


def test_send_brief_failure_on_second_part_keeps_state():
    s = State()
    s.pending = [make_classified(title=f"QA Engineer {i} " + "x" * 120, company=f"Company {i}", role="manual",
                                 level="middle", location="Remote") for i in range(60)]
    before = copy.deepcopy(s)
    sent = []

    def flaky(text):
        if sent:
            raise TelegramError("429 Too Many Requests")
        sent.append(text)

    with pytest.raises(TelegramError):
        send_brief(s, flaky, NOW, sleep=lambda x: None)
    assert len(sent) == 1 and s == before and s.last_brief_date is None


def test_send_brief_failure_keeps_pending(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    before = copy.deepcopy(s)
    def boom(text): raise TelegramError("429 Too Many Requests")
    with pytest.raises(TelegramError):
        send_brief(s, boom, NOW)
    assert s == before


def test_send_brief_success_clears_and_remembers(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    sent = []; send_brief(s, sent.append, NOW)
    assert sent and sent[0].startswith("🧪 QA vacancies · Sun 22 Nov")
    assert (s.pending, s.counts, s.warnings, s.last_brief_date) == ([], {}, [], "2026-11-22")
    assert "upwind|qa automation engineer" in s.shown_keys


def test_run_end_to_end(tmp_path, fake_fetch):
    sent = []
    run(tmp_path / "state.json", fake_fetch, sent.append, NOW)            # 12:00 Kyiv → brief
    run(tmp_path / "state.json", fake_fetch, sent.append, NOW)            # same day → no second brief
    assert len(_briefs(sent)) == 1 and load(tmp_path / "state.json").last_brief_date == "2026-11-22"


def test_main_missing_secret_returns_2(monkeypatch, capsys):
    from vacancies_bot.pipeline import main
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "secret-chat")
    assert main() == 2
    err = capsys.readouterr().err
    assert "TELEGRAM_BOT_TOKEN" in err and "secret-chat" not in err


class _FixedNow(datetime):
    fixed = NOW

    @classmethod
    def now(cls, tz=None):
        return cls.fixed.astimezone(tz) if tz else cls.fixed


def _setup_main(monkeypatch, tmp_path, fake_fetch, now_utc, force):
    import vacancies_bot.http
    import vacancies_bot.pipeline as pipeline
    sent = []
    _FixedNow.fixed = now_utc
    monkeypatch.setattr(pipeline, "datetime", _FixedNow)
    monkeypatch.setattr(pipeline, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(vacancies_bot.http, "fetch", fake_fetch)
    monkeypatch.setattr(pipeline.telegram, "send", lambda token, chat, text: sent.append(text))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok-SECRET")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "chat-SECRET")
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY",
                 "GITHUB_RUN_ID", "PREVIEW"):
        monkeypatch.delenv(name, raising=False)
    if force:
        monkeypatch.setenv("FORCE_BRIEF", "1")
    else:
        monkeypatch.delenv("FORCE_BRIEF", raising=False)
    return pipeline.main, sent


def test_main_force_brief_sends_before_nine(monkeypatch, tmp_path, fake_fetch):
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, datetime(2026, 1, 15, 6, 30, tzinfo=UTC), True)
    assert main() == 0 and len(sent) >= 1


def test_main_without_force_brief_waits_for_nine(monkeypatch, tmp_path, fake_fetch):
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, datetime(2026, 1, 15, 6, 30, tzinfo=UTC), False)
    assert main() == 0 and _briefs(sent) == []


def test_collect_survives_unexpected_detail_exception(fake_fetch, monkeypatch):
    import vacancies_bot.pipeline as pipeline

    def boom(html):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(pipeline.djinni, "parse_detail", boom)
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert any(c.vacancy.id == "djinni:859264" for c in s.pending)
    assert "Djinni: 1 vacancy page(s) could not be read" in s.warnings


def _days_later(n):
    from datetime import timedelta
    return NOW + timedelta(days=n)


def test_collect_warns_when_a_source_is_frozen_for_three_days(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert s.last_new == {"dou": "2026-11-22", "djinni": "2026-11-22"}
    collect(s, fake_fetch, _days_later(2), sleep=lambda x: None)
    assert not any("no new vacancies" in w for w in s.warnings)
    collect(s, fake_fetch, _days_later(3), sleep=lambda x: None)
    assert "DOU: no new vacancies for 3 days — check the feed" in s.warnings
    assert "Djinni: no new vacancies for 3 days — check the feed" in s.warnings


def test_collect_frozen_warning_skipped_when_feed_read_failed(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    fake_fetch.fail_prefix("https://jobs.dou.ua/", FetchError("HTTP 500"))
    collect(s, fake_fetch, _days_later(3), sleep=lambda x: None)
    assert "Djinni: no new vacancies for 3 days — check the feed" in s.warnings
    assert "DOU: no new vacancies for 3 days — check the feed" not in s.warnings
    assert "DOU: could not read feed all (HTTP 500)" in s.warnings


def test_collect_new_id_resets_frozen_clock(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    s.seen.pop("dou:376288")
    collect(s, fake_fetch, _days_later(3), sleep=lambda x: None)
    assert s.last_new["dou"] == "2026-11-25"
    assert "DOU: no new vacancies for 3 days — check the feed" not in s.warnings


_DJ_ITEM = ("<item><title>QA Automation Engineer (Middle)</title><link>https://djinni.co/jobs/{n}-qa/</link>"
            "<description>&lt;p&gt;Playwright&lt;/p&gt;</description><pubDate>Sun, 22 Nov 2026 12:00:45 +0200</pubDate>"
            "<guid>https://djinni.co/jobs/{n}-qa/</guid><category>QA Automation</category></item>")


def _djinni_feed(count):
    return ('<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
            + "".join(_DJ_ITEM.format(n=n) for n in range(1, count + 1)) + "</channel></rss>")


def test_collect_stops_fetching_pages_after_three_failures(fake_fetch):
    feed = _djinni_feed(5)
    fake_fetch.mapping[DJINNI_FEEDS["QA"]] = feed
    fake_fetch.mapping[DJINNI_FEEDS["QA Automation"]] = feed
    page_urls = []

    def fetch_page(url):
        page_urls.append(url)
        raise FetchError("timeout")

    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None, fetch_page=fetch_page)
    assert page_urls == [f"https://djinni.co/jobs/{n}-qa/" for n in (1, 2, 3)]
    assert "Djinni: 5 vacancy page(s) could not be read" in s.warnings
    assert len([c for c in s.pending if c.vacancy.source == "djinni"]) == 5


def test_collect_failure_streak_resets_on_success(fake_fetch):
    feed = _djinni_feed(5)
    fake_fetch.mapping[DJINNI_FEEDS["QA"]] = feed
    fake_fetch.mapping[DJINNI_FEEDS["QA Automation"]] = feed
    page_urls = []

    def fetch_page(url):
        page_urls.append(url)
        if url.endswith(("/2-qa/", "/3-qa/")):
            raise FetchError("timeout")
        return read_fixture("djinni_detail.html")

    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None, fetch_page=fetch_page)
    assert len(page_urls) == 5
    assert "Djinni: 2 vacancy page(s) could not be read" in s.warnings


def test_collect_stores_no_description_in_pending(fake_fetch):
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert s.pending and all(c.vacancy.description == "" for c in s.pending)


_DOU_ITEM = ("<item><title>{title}</title><link>https://jobs.dou.ua/companies/c{n}/vacancies/{n}/</link>"
             "<description>&lt;p&gt;Playwright&lt;/p&gt;</description><pubDate>Sun, 22 Nov 2026 12:00:45 +0200</pubDate>"
             "<guid>https://jobs.dou.ua/companies/c{n}/vacancies/{n}/</guid></item>")


def _dou_feed(titles):
    return ('<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
            + "".join(_DOU_ITEM.format(title=t, n=100 + i) for i, t in enumerate(titles)) + "</channel></rss>")


def test_collect_warns_when_most_dou_items_have_no_company(fake_fetch):
    fake_fetch.mapping[DOU_FEEDS["all"]] = _dou_feed(["QA Engineer Middle"] * 3)
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert "DOU: 3 new vacancies without a company — the site format may have changed" in s.warnings


def test_collect_no_company_warning_for_a_single_item(fake_fetch):
    titles = ["QA Engineer Middle"] + [f"QA Engineer Middle в Firm{i}, Київ" for i in range(5)]
    fake_fetch.mapping[DOU_FEEDS["all"]] = _dou_feed(titles)
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert not any("without a company" in w for w in s.warnings)


def _many_pending():
    s = State()
    s.pending = [make_classified(title=f"QA Engineer {i} " + "x" * 120, company=f"Company {i}", role="manual",
                                 level="middle", location="Remote") for i in range(60)]
    return s


def test_send_brief_pauses_between_parts_only():
    pauses, sent = [], []
    send_brief(_many_pending(), sent.append, NOW, sleep=pauses.append)
    assert len(sent) >= 2 and pauses == [1.0] * (len(sent) - 1)
    pauses.clear(); sent.clear()
    send_brief(State(), sent.append, NOW, sleep=pauses.append)
    assert len(sent) == 1 and pauses == []


def test_send_brief_remembers_keys_of_merged_cards():
    s = State()
    s.pending = [
        make_classified(source="dou", title="QA Engineer", company="Acme"),
        make_classified(source="djinni", title="QA Engineers", company="Acme"),
    ]
    send_brief(s, lambda text: None, NOW, sleep=lambda x: None)
    assert {"acme|qa engineer", "acme|qa engineers"} <= set(s.shown_keys)


def test_collect_rejects_after_detail_page_shows_long_experience(fake_fetch):
    fake_fetch.override("https://djinni.co/jobs/859264-qa-automation-engineer-middle/",
                        read_fixture("djinni_detail.html").replace('"monthsOfExperience":24.0',
                                                                   '"monthsOfExperience":72'))
    s = State(); collect(s, fake_fetch, NOW, sleep=lambda x: None)
    assert not any(c.vacancy.id == "djinni:859264" for c in s.pending)
    assert s.counts.get("over_4_years") == 1


def test_run_keeps_collected_state_when_send_fails(tmp_path, fake_fetch):
    def boom(text):
        raise TelegramError("boom")

    path = tmp_path / "state.json"
    with pytest.raises(TelegramError):
        run(path, fake_fetch, boom, NOW)
    saved = load(path)
    assert {c.vacancy.id for c in saved.pending} >= {"dou:376288", "djinni:859264"}
    assert "dou:376288" in saved.seen and saved.last_brief_date is None


def test_run_hides_a_repost_with_a_new_id_on_the_next_day(tmp_path, fake_fetch):
    fake_fetch.mapping[DJINNI_FEEDS["QA"]] = EMPTY_RSS
    fake_fetch.mapping[DJINNI_FEEDS["QA Automation"]] = EMPTY_RSS
    path = tmp_path / "state.json"
    sent = []
    fake_fetch.mapping[DOU_FEEDS["all"]] = _dou_feed(["QA Engineer Middle в Acme, Київ"])
    fake_fetch.mapping[DOU_FEEDS["1-3"]] = EMPTY_RSS
    run(path, fake_fetch, sent.append, NOW)
    assert "Acme" in sent[0]
    fake_fetch.mapping[DOU_FEEDS["all"]] = _dou_feed(["x", "QA Engineer Middle в Acme, Київ"]).replace(
        "vacancies/100/", "vacancies/999/")
    run(path, fake_fetch, sent.append, _days_later(1))
    briefs = _briefs(sent)
    assert len(briefs) == 2 and "Acme" not in briefs[1] and "1 reposts" in briefs[1]


def test_main_prints_summary_without_secrets(monkeypatch, tmp_path, fake_fetch, capsys):
    fake_fetch.fail_prefix("https://jobs.dou.ua/", FetchError("HTTP 500"))
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, NOW, False)
    assert main() == 0
    out = capsys.readouterr().out
    assert "New vacancies this run:" in out and "Pending:" in out and "Rejected:" in out
    assert "Warning: DOU: could not read feed all (HTTP 500)" in out
    assert "Brief sent: 1 part(s)" in out and "Run report sent" in out
    assert "tok-SECRET" not in out and "chat-SECRET" not in out


def test_main_fetches_detail_pages_without_retries(monkeypatch, tmp_path, fake_fetch):
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, NOW, False)
    main()
    page_calls = [kw for url, kw in zip(fake_fetch.urls, fake_fetch.kwargs) if "/jobs/859264" in url]
    assert page_calls and all(kw == {"retries": 0, "timeout": 15} for kw in page_calls)


def test_main_preview_ignores_and_keeps_state(monkeypatch, tmp_path, fake_fetch, capsys):
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, NOW, True)
    assert main() == 0
    before = (tmp_path / "state.json").read_bytes()
    sent.clear()
    monkeypatch.setenv("PREVIEW", "1")
    assert main() == 0
    assert sent[0].startswith("🧪 QA vacancies (preview)")
    assert "1. <b>" in sent[0]                      # vacancies already shown appear again
    assert (tmp_path / "state.json").read_bytes() == before
    assert "state not changed" in capsys.readouterr().out


def test_run_sends_a_report_after_the_brief_when_there_are_problems(tmp_path, fake_fetch):
    fake_fetch.fail_prefix("https://jobs.dou.ua/", FetchError("HTTP 500"))
    sent = []
    result = run(tmp_path / "state.json", fake_fetch, sent.append, NOW, url="https://x.test/runs/1")
    assert len(sent) == 2
    assert "⚠️ 5 problem(s) — details in the run report" in sent[0]
    assert sent[1].startswith("🔧 <b>Run report")
    assert "DOU: could not read feed all (HTTP 500)" in sent[1] and "https://x.test/runs/1" in sent[1]
    assert result.brief == "sent (1 part)" and len(result.warnings) == 5


def test_run_reports_problems_even_when_no_brief_is_due(tmp_path, fake_fetch):
    fake_fetch.fail_prefix("https://jobs.dou.ua/", FetchError("HTTP 500"))
    sent = []
    result = run(tmp_path / "state.json", fake_fetch, sent.append, datetime(2026, 11, 22, 5, 0, tzinfo=UTC))
    assert len(sent) == 1 and sent[0].startswith("🔧 <b>Run report")
    assert result.brief.startswith("not due")


def _github_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))


def test_main_reports_a_crash_to_telegram(monkeypatch, tmp_path, fake_fetch, capsys):
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, NOW, False)
    _github_env(monkeypatch, tmp_path)
    (tmp_path / "state.json").write_text("{broken", encoding="utf-8")
    assert main() == 1
    assert len(sent) == 1 and sent[0].startswith("❌ <b>Run failed")
    assert "StateError" in sent[0] and "https://github.com/o/r/actions/runs/7" in sent[0]
    assert "tok-SECRET" not in sent[0] and "chat-SECRET" not in sent[0]
    assert (tmp_path / "output").read_text() == "crash_reported=true\n"
    assert "Run failed" in (tmp_path / "summary").read_text()
    err = capsys.readouterr().err
    assert "Traceback" in err and "tok-SECRET" not in err


def test_main_survives_when_the_crash_report_cannot_be_sent(monkeypatch, tmp_path, fake_fetch, capsys):
    import vacancies_bot.pipeline as pipeline
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, NOW, False)
    _github_env(monkeypatch, tmp_path)

    def down(token, chat, text):
        raise TelegramError("Telegram API error: chat not found")

    monkeypatch.setattr(pipeline.telegram, "send", down)
    (tmp_path / "state.json").write_text("{broken", encoding="utf-8")
    assert main() == 1
    assert not (tmp_path / "output").exists()                 # the workflow alert step must still run
    assert "Could not send the crash report: TelegramError" in capsys.readouterr().err


def test_main_writes_the_run_summary_for_the_actions_page(monkeypatch, tmp_path, fake_fetch):
    main, sent = _setup_main(monkeypatch, tmp_path, fake_fetch, NOW, False)
    _github_env(monkeypatch, tmp_path)
    assert main() == 0
    summary = (tmp_path / "summary").read_text()
    assert "| New vacancies |" in summary and "| Brief | sent (1 part) |" in summary
    assert not (tmp_path / "output").exists()


def test_run_after_todays_brief_does_nothing(tmp_path, fake_fetch, capsys):
    path = tmp_path / "state.json"
    sent = []
    run(path, fake_fetch, sent.append, NOW)                      # the brief
    before, requests = path.read_bytes(), len(fake_fetch.urls)
    sent.clear()
    result = run(path, fake_fetch, sent.append, NOW)             # a backup run on the same day
    assert sent == [] and len(fake_fetch.urls) == requests       # no messages, no feed reads
    assert path.read_bytes() == before
    assert result.brief == "already sent today" and result.new_count == 0
    assert "Brief already sent today: nothing to do" in capsys.readouterr().out


def test_forced_run_after_todays_brief_still_sends(tmp_path, fake_fetch):
    path = tmp_path / "state.json"
    sent = []
    run(path, fake_fetch, sent.append, NOW)
    sent.clear()
    run(path, fake_fetch, sent.append, NOW, force_brief=True)
    assert len(_briefs(sent)) == 1
