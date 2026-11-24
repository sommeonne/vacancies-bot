import functools
import os
import sys
import time
import traceback
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from vacancies_bot import http, report, telegram
from vacancies_bot.brief import TITLE, render
from vacancies_bot.classify import classify
from vacancies_bot.dedupe import build_cards
from vacancies_bot.http import FetchError
from vacancies_bot.report import RunResult
from vacancies_bot.sources import dou, djinni
from vacancies_bot.state import State, load, prune, save

KYIV = ZoneInfo("Europe/Kyiv")
BRIEF_HOUR = 9
MAX_AGE_DAYS = 3
FROZEN_DAYS = 3
MAX_PAGE_FAILURES = 3
MIN_NO_COMPANY = 3
PART_DELAY_S = 1.0
DETAIL_DELAY_S = 1.0
STATE_PATH = Path("state/state.json")


def should_send_brief(now: datetime, last_brief_date: str | None) -> bool:
    local = now.astimezone(KYIV)
    return local.hour >= BRIEF_HOUR and last_brief_date != local.date().isoformat()


def collect(
    state: State,
    fetch: Callable[[str], str],
    now: datetime,
    sleep: Callable[[float], None] = time.sleep,
    fetch_page: Callable[[str], str] | None = None,
) -> int:
    """Collect new vacancies into `state`. Returns how many IDs were new."""
    fetch_page = fetch_page or fetch
    page_failures = 0  # consecutive
    today = now.astimezone(KYIV).date()
    dou_items, dou_warnings = dou.collect(fetch)
    djinni_items, djinni_warnings = djinni.collect_feeds(fetch)
    warnings = dou_warnings + djinni_warnings
    pages_read = 0
    unreadable = 0
    new_sources: set[str] = set()
    new_count = 0
    accepted = {"dou": 0, "djinni": 0}
    no_company = {"dou": 0, "djinni": 0}
    for vacancy in dou_items + djinni_items:
        if vacancy.id in state.seen:
            continue
        state.seen[vacancy.id] = today.isoformat()
        new_sources.add(vacancy.source)
        new_count += 1
        if now - vacancy.published > timedelta(days=MAX_AGE_DAYS):
            continue
        item = classify(vacancy)
        if vacancy.source == "djinni" and item.reject is None:
            detail = None
            if page_failures < MAX_PAGE_FAILURES:
                if pages_read:
                    sleep(DETAIL_DELAY_S)
                pages_read += 1
                try:
                    detail = djinni.parse_detail(fetch_page(vacancy.url))
                    if detail is not None:
                        djinni.apply_detail(vacancy, detail)
                        item = classify(vacancy)
                except Exception:  # any failure on one page must not stop the run
                    detail = None
                page_failures = 0 if detail is not None else page_failures + 1
            if detail is None:
                unreadable += 1
        if item.reject is None:
            vacancy.description = ""  # not needed after classification; keeps the state file small
            state.pending.append(item)
            accepted[vacancy.source] += 1
            no_company[vacancy.source] += vacancy.company is None
        else:
            state.counts[item.reject.value] = state.counts.get(item.reject.value, 0) + 1
    for source, label, source_warnings in (
        ("dou", "DOU", dou_warnings),
        ("djinni", "Djinni", djinni_warnings),
    ):
        if source in new_sources or source not in state.last_new:
            state.last_new[source] = today.isoformat()
            continue
        read_failed = any("could not read feed" in w or "not valid RSS" in w for w in source_warnings)
        if not read_failed and (today - date.fromisoformat(state.last_new[source])).days >= FROZEN_DAYS:
            warnings.append(f"{label}: no new vacancies for {FROZEN_DAYS} days — check the feed")
    for source, label in (("dou", "DOU"), ("djinni", "Djinni")):
        n = no_company[source]
        if n >= MIN_NO_COMPANY and n * 2 >= accepted[source]:
            warnings.append(f"{label}: {n} new vacancies without a company — the site format may have changed")
    if unreadable:
        warnings.append(f"Djinni: {unreadable} vacancy page(s) could not be read")
    for warning in warnings:
        if warning not in state.warnings:
            state.warnings.append(warning)
    prune(state, today)
    return new_count


def send_brief(
    state: State,
    send: Callable[[str], None],
    now: datetime,
    sleep: Callable[[float], None] = time.sleep,
    title: str = TITLE,
) -> int:
    """Send the brief and reset the state. Returns the number of parts sent."""
    today = now.astimezone(KYIV).date()
    cards, duplicates, reposts = build_cards(state.pending, state.shown_keys)
    counts = dict(state.counts)
    counts["duplicates"] = duplicates
    counts["reposts"] = reposts
    parts = render(cards, counts, state.warnings, today, title)
    for number, part in enumerate(parts):
        if number:
            sleep(PART_DELAY_S)
        send(part)
    for c in cards:
        for key in c.keys:
            state.shown_keys[key] = today.isoformat()
    state.pending = []
    state.counts = {}
    state.warnings = []
    state.last_brief_date = today.isoformat()
    return len(parts)


def _parts(n: int) -> str:
    return f"sent ({n} part{'s' if n != 1 else ''})"


def _report_problems(result: RunResult, send: Callable[[str], None], now: datetime, url: str | None) -> None:
    if result.warnings:
        send(report.problems_report(result, now.astimezone(KYIV), url))
        print("Run report sent")


def run(
    state_path: Path,
    fetch: Callable[[str], str],
    send: Callable[[str], None],
    now: datetime,
    force_brief: bool = False,
    fetch_page: Callable[[str], str] | None = None,
    url: str | None = None,
) -> RunResult:
    state = load(state_path)
    if not force_brief and state.last_brief_date == now.astimezone(KYIV).date().isoformat():
        # a backup run: the brief went out today, so stay silent and change nothing
        print("Brief already sent today: nothing to do")
        return RunResult(0, len(state.pending), dict(state.counts), list(state.warnings), "already sent today")
    new_count = collect(state, fetch, now, fetch_page=fetch_page)
    save(state, state_path)
    result = RunResult(new_count, len(state.pending), dict(state.counts), list(state.warnings), "")
    print(f"New vacancies this run: {new_count}")
    print(f"Pending: {len(state.pending)}")
    print("Rejected: " + (", ".join(f"{k}={v}" for k, v in sorted(state.counts.items())) or "none"))
    for warning in state.warnings:
        print(f"Warning: {warning}")
    if force_brief or should_send_brief(now, state.last_brief_date):
        parts = send_brief(state, send, now)
        save(state, state_path)
        result.brief = _parts(parts)
        print(f"Brief sent: {parts} part(s)")
    else:
        result.brief = f"not due (before {BRIEF_HOUR:02d}:00 Kyiv or already sent today)"
        print("Brief not due")
    _report_problems(result, send, now, url)
    return result


def run_preview(
    fetch: Callable[[str], str],
    send: Callable[[str], None],
    now: datetime,
    fetch_page: Callable[[str], str] | None = None,
    url: str | None = None,
) -> RunResult:
    """Send a brief built from an empty state: the vacancies of the last days. Nothing is saved."""
    state = State()
    new_count = collect(state, fetch, now, fetch_page=fetch_page)
    result = RunResult(new_count, len(state.pending), dict(state.counts), list(state.warnings), "")
    parts = send_brief(state, send, now, title=f"{TITLE} (preview)")
    result.brief = f"preview {_parts(parts)}"
    print(f"Preview: {new_count} vacancies read, {parts} part(s) sent, state not changed")
    _report_problems(result, send, now, url)
    return result


def _append_env_file(name: str, text: str) -> None:
    """Append to a file that GitHub Actions names in an environment variable (no-op outside Actions)."""
    path = os.environ.get(name)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    missing = [name for name, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", chat_id)) if not value]
    if missing:
        print(f"Missing environment variable(s): {', '.join(missing)}", file=sys.stderr)
        return 2

    def send(text: str) -> None:
        telegram.send(token, chat_id, text)

    secrets = [token, chat_id]
    now = datetime.now(KYIV)
    url = report.run_url(os.environ)
    fetch_page = functools.partial(http.fetch, retries=0, timeout=15)
    try:
        if os.environ.get("PREVIEW") == "1":
            result = run_preview(http.fetch, send, now, fetch_page=fetch_page, url=url)
        else:
            result = run(
                STATE_PATH,
                http.fetch,
                send,
                now,
                force_brief=os.environ.get("FORCE_BRIEF") == "1",
                fetch_page=fetch_page,
                url=url,
            )
    except Exception as exc:  # report every crash, then fail the step
        print(report.redact("".join(traceback.format_exception(exc)), secrets), file=sys.stderr)
        _append_env_file("GITHUB_STEP_SUMMARY", report.crash_summary(exc, secrets))
        try:
            send(report.crash_report(exc, now, url, secrets))
        except Exception as send_exc:
            print(report.redact(f"Could not send the crash report: {type(send_exc).__name__}: {send_exc}", secrets),
                  file=sys.stderr)
        else:
            _append_env_file("GITHUB_OUTPUT", "crash_reported=true\n")  # the workflow alert step skips then
            print("Crash report sent", file=sys.stderr)
        return 1
    _append_env_file("GITHUB_STEP_SUMMARY", report.step_summary(result))
    return 0
