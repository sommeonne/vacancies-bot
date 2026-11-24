# vacancies-bot

A bot that runs in GitHub Actions every morning. It collects new QA vacancies from DOU and Djinni, stores them in `state/state.json`, and sends one Telegram brief per day.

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

- The workflow `bot.yml` runs at 07:07 UTC: 09:07 Kyiv time in winter (UTC+2), 10:07 in summer (UTC+3). Two backup runs follow at 07:27 and 07:47 UTC, because GitHub can delay or drop a scheduled run.
- A backup trigger on the Mac starts the workflow at 09:55 Kyiv time and at each login. See "Backup trigger on the Mac".
- The brief goes out on the first run at or after 09:00 Kyiv time. A manual run before 09:00 only collects, unless you force the brief.
- After today's brief, a run does nothing and sends nothing. To send again, use `force_brief=true` or `preview=true`.
- The feeds keep 2 to 25 days of vacancies, so one run per day misses nothing.
- State lives in `state/state.json` on the `main` branch. The workflow commits it after each run.

## Messages and errors

| Message | When | What to do |
|---|---|---|
| 🧪 QA vacancies | every day | read it |
| 🔧 Run report | the run had problems, for example a feed could not be read | read the list; if a problem repeats for days, open the run log |
| ❌ Run failed (with an error and a traceback) | the bot crashed | open the run log; see "After a failure" |
| ❌ vacancies bot: run failed (short, with step names) | a step outside the bot failed: checkout, setup, a timeout, or the state save | open the run log; see "After a failure" |
| nothing by 11:00 Kyiv | GitHub did not start any of the 3 runs, and the Mac trigger did not run (Mac off) or failed | run `scripts/mac_trigger.sh status`, then start "Run workflow" in the Actions tab |

Each run also shows a summary on its run page in the Actions tab: counts, the brief status, and the problems.

### After a failure

1. Open the run link in the message.
2. If the cause is temporary, start a new run with "Run workflow" (manual dispatch). Do not use "Re-run jobs".
3. Never edit `state/state.json` by hand, unless the file is corrupt.

## Setup

1. In Telegram, open @BotFather, send `/newbot`, keep the token. Open the new bot and send it any message.
2. In your own terminal: `gh secret set TELEGRAM_BOT_TOKEN -R serhiibrukaliuk/vacancies-bot` (prompts for the value).
3. Find the chat ID: `read -s TOKEN; curl -s "https://api.telegram.org/bot$TOKEN/getUpdates" | python3 -c 'import sys,json; print({u["message"]["chat"]["id"] for u in json.load(sys.stdin)["result"] if "message" in u})'`
4. `gh secret set TELEGRAM_CHAT_ID -R serhiibrukaliuk/vacancies-bot` (prompts for the value).

Never put a token in the README, a commit, or a log.

## Backup trigger on the Mac

GitHub did not start any scheduled run of this repo on 2026-11-23 and 2026-11-24. A launchd job on the Mac starts the workflow with `gh workflow run` every day at 09:55 local time and at each login. If the Mac sleeps at 09:55, the job runs when the Mac wakes. A run after today's brief does nothing, so extra runs are safe.

```sh
scripts/mac_trigger.sh install    # needs gh, logged in (gh auth status)
scripts/mac_trigger.sh status     # loaded or not, and the last log lines
scripts/mac_trigger.sh run-now    # start the workflow now
scripts/mac_trigger.sh uninstall
```

Log: `~/Library/Logs/vacancies-bot-trigger.log`. The Actions tab shows these runs with the event `workflow_dispatch`. GitHub's own runs show the event `schedule`.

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
