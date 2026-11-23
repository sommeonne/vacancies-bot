"""Run reports: Telegram messages about problems and crashes, and the summary on the Actions run page."""
import traceback
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from html import escape

from vacancies_bot.brief import MAX_LEN, day_text, telegram_len

MAX_WARNING = 300  # characters of one problem line
MAX_WARNINGS = 10  # problem lines in one report
MAX_ERROR = 500  # characters of the error message
MAX_TRACEBACK = 2500  # characters of the traceback tail


@dataclass
class RunResult:
    new_count: int
    pending: int
    rejected: dict[str, int]
    warnings: list[str]
    brief: str  # e.g. "sent (1 part)", "not due ..."


def run_url(env: Mapping[str, str]) -> str | None:
    """Link to the current GitHub Actions run, or None outside Actions."""
    try:
        return f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    except KeyError:
        return None


def redact(text: str, secrets: Iterable[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _title(icon: str, name: str, now: datetime) -> str:
    return f"{icon} <b>{name} · {day_text(now.date())} {now:%H:%M}</b>"


def _link(url: str | None) -> list[str]:
    return [f'<a href="{escape(url, quote=True)}">Open the run log</a>'] if url else []


def problems_report(result: RunResult, now: datetime, url: str | None) -> str:
    """Telegram message that lists the problems of a run. `now` is in Kyiv time."""
    stats = f"New vacancies: {result.new_count} · Brief: {escape(result.brief, quote=False)}"
    shown = min(len(result.warnings), MAX_WARNINGS)
    while True:
        lines = [_title("🔧", "Run report", now)]
        lines += [f"⚠️ {escape(_cut(w, MAX_WARNING), quote=False)}" for w in result.warnings[:shown]]
        if len(result.warnings) > shown:
            lines.append(f"⚠️ and {len(result.warnings) - shown} more problem(s) — see the run log")
        text = "\n".join(lines + [stats] + _link(url))
        if telegram_len(text) <= MAX_LEN or shown == 0:
            return text
        shown -= 1


def crash_report(exc: BaseException, now: datetime, url: str | None, secrets: Iterable[str]) -> str:
    """Telegram message about a crash: error, traceback tail, run link. Secrets are removed."""
    secrets = list(secrets)
    error = escape(_cut(redact(str(exc), secrets), MAX_ERROR), quote=False)
    trace = redact("".join(traceback.format_exception(exc)).rstrip(), secrets)
    limit = MAX_TRACEBACK
    while True:
        tail = trace if len(trace) <= limit else "…" + (trace[-limit:] if limit else "")
        text = "\n".join(
            [_title("❌", "Run failed", now), f"<b>{type(exc).__name__}</b>: {error}",
             f"<pre>{escape(tail, quote=False)}</pre>"] + _link(url)
        )
        if telegram_len(text) <= MAX_LEN:
            return text
        limit //= 2


def step_summary(result: RunResult) -> str:
    """Markdown for the Actions run page."""
    rejected = ", ".join(f"{k}={v}" for k, v in sorted(result.rejected.items())) or "none"
    lines = [
        "## Vacancies bot run",
        "",
        "| | |",
        "|---|---|",
        f"| New vacancies | {result.new_count} |",
        f"| Pending | {result.pending} |",
        f"| Rejected | {rejected} |",
        f"| Brief | {result.brief} |",
        "",
    ]
    if result.warnings:
        lines.append("### Problems")
        lines += [f"- ⚠️ {w}" for w in result.warnings]
    else:
        lines.append("No problems.")
    return "\n".join(lines) + "\n"


def crash_summary(exc: BaseException, secrets: Iterable[str]) -> str:
    """Markdown for the Actions run page after a crash. Secrets are removed."""
    trace = redact("".join(traceback.format_exception(exc)).rstrip(), secrets)
    return f"## ❌ Run failed\n\n```\n{trace}\n```\n"
