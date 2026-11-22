import os
import sys
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from vacancies_bot import http, telegram
from vacancies_bot.brief import render
from vacancies_bot.classify import classify
from vacancies_bot.dedupe import build_cards, card_key
from vacancies_bot.http import FetchError
from vacancies_bot.sources import dou, djinni
from vacancies_bot.state import State, load, prune, save

KYIV = ZoneInfo("Europe/Kyiv")
BRIEF_HOUR = 9
MAX_AGE_DAYS = 3
FROZEN_DAYS = 3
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
) -> None:
    today = now.astimezone(KYIV).date()
    dou_items, dou_warnings = dou.collect(fetch)
    djinni_items, djinni_warnings = djinni.collect_feeds(fetch)
    warnings = dou_warnings + djinni_warnings
    pages_read = 0
    unreadable = 0
    new_sources: set[str] = set()
    for vacancy in dou_items + djinni_items:
        if vacancy.id in state.seen:
            continue
        state.seen[vacancy.id] = today.isoformat()
        new_sources.add(vacancy.source)
        if now - vacancy.published > timedelta(days=MAX_AGE_DAYS):
            continue
        item = classify(vacancy)
        if vacancy.source == "djinni" and item.reject is None:
            if pages_read:
                sleep(DETAIL_DELAY_S)
            pages_read += 1
            try:
                detail = djinni.parse_detail(fetch(vacancy.url))
                if detail is not None:
                    djinni.apply_detail(vacancy, detail)
                    item = classify(vacancy)
            except Exception:  # any failure on one page must not stop the run
                detail = None
            if detail is None:
                unreadable += 1
        if item.reject is None:
            state.pending.append(item)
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
    if unreadable:
        warnings.append(f"Djinni: {unreadable} vacancy page(s) could not be read")
    for warning in warnings:
        if warning not in state.warnings:
            state.warnings.append(warning)
    prune(state, today)


def send_brief(state: State, send: Callable[[str], None], now: datetime) -> None:
    today = now.astimezone(KYIV).date()
    cards, duplicates, reposts = build_cards(state.pending, state.shown_keys)
    counts = dict(state.counts)
    counts["duplicates"] = duplicates
    counts["reposts"] = reposts
    for part in render(cards, counts, state.warnings, today):
        send(part)
    for c in cards:
        key = card_key(c.item)
        if key is not None:
            state.shown_keys[key] = today.isoformat()
    state.pending = []
    state.counts = {}
    state.warnings = []
    state.last_brief_date = today.isoformat()


def run(
    state_path: Path,
    fetch: Callable[[str], str],
    send: Callable[[str], None],
    now: datetime,
    force_brief: bool = False,
) -> None:
    state = load(state_path)
    collect(state, fetch, now)
    save(state, state_path)
    if force_brief or should_send_brief(now, state.last_brief_date):
        send_brief(state, send, now)
        save(state, state_path)


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    missing = [name for name, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", chat_id)) if not value]
    if missing:
        print(f"Missing environment variable(s): {', '.join(missing)}", file=sys.stderr)
        return 2
    run(
        STATE_PATH,
        http.fetch,
        lambda text: telegram.send(token, chat_id, text),
        datetime.now(KYIV),
        force_brief=os.environ.get("FORCE_BRIEF") == "1",
    )
    return 0
