from datetime import datetime
from zoneinfo import ZoneInfo

from vacancies_bot.brief import MAX_LEN, telegram_len
from vacancies_bot.report import (
    RunResult,
    crash_report,
    crash_summary,
    problems_report,
    redact,
    run_url,
    step_summary,
)

NOW = datetime(2026, 11, 23, 9, 7, tzinfo=ZoneInfo("Europe/Kyiv"))
URL = "https://github.com/o/r/actions/runs/1"


def _result(**overrides) -> RunResult:
    fields = dict(new_count=12, pending=5, rejected={"senior_lead": 3}, warnings=[], brief="sent (1 part)")
    fields.update(overrides)
    return RunResult(**fields)


def _boom(message: str) -> Exception:
    try:
        raise RuntimeError(message)
    except RuntimeError as exc:
        return exc


def test_run_url_from_github_env():
    env = {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1"}
    assert run_url(env) == URL
    assert run_url({}) is None


def test_redact_hides_every_secret_and_ignores_empty_ones():
    assert redact("tok-1 sent to chat-2", ["tok-1", "chat-2", ""]) == "*** sent to ***"


def test_problems_report_lists_warnings_stats_and_link():
    text = problems_report(_result(warnings=["DOU: could not read feed all (HTTP 500)", "A <b> & c"]), NOW, URL)
    assert text == (
        "🔧 <b>Run report · Mon 23 Nov 09:07</b>\n"
        "⚠️ DOU: could not read feed all (HTTP 500)\n"
        "⚠️ A &lt;b&gt; &amp; c\n"
        "New vacancies: 12 · Brief: sent (1 part)\n"
        f'<a href="{URL}">Open the run log</a>')


def test_problems_report_without_url_has_no_link():
    assert "<a " not in problems_report(_result(warnings=["w"]), NOW, None)


def test_problems_report_caps_long_lists_and_fits_telegram():
    warnings = [f"{i:02d} " + "😀" * 400 for i in range(30)]
    text = problems_report(_result(warnings=warnings), NOW, URL)
    assert telegram_len(text) <= MAX_LEN
    assert "⚠️ 00 " in text and "more problem(s)" in text
    assert text.endswith("Open the run log</a>")


def test_crash_report_shows_error_and_traceback_without_secrets():
    text = crash_report(_boom("bad <state> for tok-SECRET"), NOW, URL, ["tok-SECRET", "chat-SECRET"])
    assert text.startswith("❌ <b>Run failed · Mon 23 Nov 09:07</b>\n<b>RuntimeError</b>: bad &lt;state&gt; for ***\n<pre>")
    assert "Traceback (most recent call last):" in text and "_boom" in text
    assert "tok-SECRET" not in text
    assert text.endswith(f'</pre>\n<a href="{URL}">Open the run log</a>')


def test_crash_report_fits_telegram_with_a_huge_error():
    text = crash_report(_boom("😀" * 10000), NOW, URL, [])
    assert telegram_len(text) <= MAX_LEN
    assert "</pre>" in text and text.endswith("Open the run log</a>")


def test_step_summary_shows_counts_and_problems():
    text = step_summary(_result(warnings=["DOU: could not read feed all (HTTP 500)"]))
    assert "| New vacancies | 12 |" in text and "| Brief | sent (1 part) |" in text
    assert "| Rejected | senior_lead=3 |" in text
    assert "- ⚠️ DOU: could not read feed all (HTTP 500)" in text


def test_step_summary_without_problems():
    assert "No problems" in step_summary(_result(rejected={}))


def test_crash_summary_has_redacted_traceback():
    text = crash_summary(_boom("x tok-SECRET"), ["tok-SECRET"])
    assert text.startswith("## ❌ Run failed")
    assert "RuntimeError: x ***" in text and "tok-SECRET" not in text
