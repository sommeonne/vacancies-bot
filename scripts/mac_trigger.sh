#!/bin/sh
# Backup trigger on a Mac: starts the bot workflow every day at 09:55 local time,
# and at each login. GitHub can delay or drop scheduled runs. A run after today's
# brief does nothing, so extra runs are safe.
#
# Usage: scripts/mac_trigger.sh install | uninstall | status | run-now
# Needs: the gh CLI, logged in with access to the repo (gh auth status).
set -eu

LABEL="local.vacancies-bot.trigger"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/vacancies-bot-trigger.log"
REPO="serhiibrukaliuk/vacancies-bot"
HOUR=9
MINUTE=55

case "${1:-}" in
  install)
    GH=$(command -v gh) || { echo "gh is not installed" >&2; exit 1; }
    gh auth status >/dev/null 2>&1 || { echo "gh is not logged in: run gh auth login" >&2; exit 1; }
    mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>echo "\$(date '+%Y-%m-%d %H:%M:%S %Z') start"; "$GH" workflow run bot.yml -R $REPO --ref main &amp;&amp; echo ok || echo "FAILED (exit \$?)"</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MINUTE</integer></dict>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
    plutil -lint "$PLIST" >/dev/null
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    echo "Installed: $PLIST"
    echo "Runs daily at $(printf '%02d:%02d' $HOUR $MINUTE) local time and at login. Log: $LOG"
    ;;
  uninstall)
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Removed: $PLIST"
    ;;
  status)
    if launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then echo "loaded: $LABEL"; else echo "not loaded: $LABEL"; fi
    [ -f "$LOG" ] && tail -n 6 "$LOG" || echo "no log yet: $LOG"
    ;;
  run-now)
    launchctl kickstart "gui/$(id -u)/$LABEL"
    echo "Started. Log: $LOG"
    ;;
  *)
    echo "Usage: $0 install | uninstall | status | run-now" >&2
    exit 2
    ;;
esac
