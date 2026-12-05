#!/usr/bin/env bash
# Offline test for watchdog-ghost-mark.sh early-close handling using a temp ARIA_HOME.
set -Eeuo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
WATCHDOG="$REPO_ROOT/watchdog-ghost-mark.sh"
TODAY="$(date +%F)"

TMP_HOME="$(mktemp -d -t ghost-mark-early-close-XXXXXX)"
trap 'rm -rf "$TMP_HOME"' EXIT
mkdir -p "$TMP_HOME/logs"
ERR_FILE="$TMP_HOME/logs/${TODAY}_daily-scan-ghost-mark-stderr.log"

# (1) ERR_FILE with Early-close skip line -> watchdog exits 0, no Telegram alert attempt
cat >"$ERR_FILE" <<EOF
[2026-12-03 18:00:00 UTC] Early-close skip → $TODAY closes 13:00 ET; no marks on half-days.
EOF

STDERR_1="$TMP_HOME/stderr_1.log"
if ! ARIA_HOME="$TMP_HOME" env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID bash "$WATCHDOG" 2>"$STDERR_1"; then
  echo "FAIL: watchdog exited nonzero on early-close ERR_FILE" >&2
  cat "$STDERR_1" >&2
  exit 1
fi
if grep -qF "Telegram not configured" "$STDERR_1"; then
  echo "FAIL: watchdog tried to alert on early-close ERR_FILE" >&2
  cat "$STDERR_1" >&2
  exit 1
fi
echo "PASS: early-close line satisfies watchdog with exit 0 and no alert"

# (2) ERR_FILE lacking both Done and Early-close skip -> watchdog tries to alert (prints Telegram not configured & exits nonzero)
cat >"$ERR_FILE" <<EOF
[2026-12-03 18:00:00 UTC] Fetching settled closes -> $TMP_HOME/state/ghost/settled_closes.json
EOF

STDERR_2="$TMP_HOME/stderr_2.log"
set +e
ARIA_HOME="$TMP_HOME" env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID bash "$WATCHDOG" 2>"$STDERR_2"
EC_2=$?
set -e
if [ "$EC_2" -eq 0 ]; then
  echo "FAIL: watchdog exited 0 when ERR_FILE lacked both Done and Early-close skip lines" >&2
  exit 1
fi
if ! grep -qF "Telegram not configured" "$STDERR_2"; then
  echo "FAIL: watchdog did not attempt Telegram alert when ERR_FILE lacked both lines" >&2
  cat "$STDERR_2" >&2
  exit 1
fi
echo "PASS: missing Done/Early-close lines triggers watchdog alert attempt (exit $EC_2)"
