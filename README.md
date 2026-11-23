# vacancies-bot

A bot that runs in GitHub Actions every 3 hours, at minute 7 (plus one extra run at 07:07 UTC). It collects new QA vacancies from DOU and Djinni and stores them in `state/state.json`. It sends one Telegram brief per day.

## Filter rules

- Roles: manual QA, automation QA, SDET.
- Middle level: a title with a Middle word shows with any required years under 5. With no level word, 2-4 years of required experience means Middle.
- Junior level: shown only for automation and SDET roles.
- Titles with senior, lead, head, manager, principal, staff, architect, director, trainee, or intern are excluded.
- Roles that require 5+ years are excluded.
- A vacancy with no level and no years is shown as "level unclear".
- Stack match: Playwright with TypeScript, JavaScript, or Python, or pytest. These vacancies are shown first.
- Other automation stacks are shown in a short list.

## Schedule and state

- The workflow `bot.yml` runs every 3 hours at minute 7. The 06:07 UTC run is 09:07 Kyiv time in summer (UTC+3). The extra 07:07 UTC run is 09:07 Kyiv time in winter (UTC+2).
- The brief goes out on the first run at or after 09:00 Kyiv time.
- State lives in `state/state.json` on the `main` branch. The workflow commits it after each run.

## After an alert

1. Open the run link in the alert message.
2. If the cause is temporary, start a new run with "Run workflow" (manual dispatch). Do not use "Re-run jobs".
3. Never edit `state/state.json` by hand, unless the file is corrupt.

## Setup

1. In Telegram, open @BotFather, send `/newbot`, keep the token. Open the new bot and send it any message.
2. In your own terminal: `gh secret set TELEGRAM_BOT_TOKEN -R serhiibrukaliuk/vacancies-bot` (prompts for the value).
3. Find the chat ID: `read -s TOKEN; curl -s "https://api.telegram.org/bot$TOKEN/getUpdates" | python3 -c 'import sys,json; print({u["message"]["chat"]["id"] for u in json.load(sys.stdin)["result"] if "message" in u})'`
4. `gh secret set TELEGRAM_CHAT_ID -R serhiibrukaliuk/vacancies-bot` (prompts for the value).

Never put a token in the README, a commit, or a log.

## Manual run

Send the brief now:

```
gh workflow run bot.yml -R serhiibrukaliuk/vacancies-bot -f force_brief=true
```

Preview the brief with the vacancies of the last 3 days. The state does not change, and the daily brief still comes:

```
gh workflow run bot.yml -R serhiibrukaliuk/vacancies-bot -f preview=true
```

Diagnostics (checks that the sources respond):

```
gh workflow run probe.yml -R serhiibrukaliuk/vacancies-bot
```

## Local development

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest
```
