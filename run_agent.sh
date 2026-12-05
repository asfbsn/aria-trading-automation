#!/bin/bash
# Lets Claude Code (the Orchestrator) delegate a task to a coding agent backend.
#
# Usage:
#   ./run_agent.sh [--backend agy|codex] [--model <id>] "<prompt>"
#
# Defaults to agy (gemini). opencode is disabled (2026-09-15, explicit
# instruction) -- gemini and codex only. The legacy no-flag form
#   ./run_agent.sh "<prompt>"
# still works, now against agy instead of opencode.
#
# codex runs via the `codex` CLI, authenticated against a ChatGPT Plus login
# (not an API key). Model is fixed to whatever ~/.codex/config.toml sets
# (gpt-5.6-terra as of 2026-09-08); --model here selects *reasoning effort*
# (low|medium|high), not a model id. Sandboxed workspace-write (-s
# workspace-write), not the full-bypass posture opencode/agy use -- confined
# to this repo, no network egress. That last part matters here specifically:
# a delegated task that needs to fetch fresh yfinance/IBKR data (most
# research/backtest work) CANNOT use codex by default -- route those to agy,
# or opt in per call with CODEX_NETWORK_ACCESS=true (see below).
# codex is the right lane for pure code edits/refactors on already-present
# data or files (e.g. tonight's CodeRabbit-fix pattern), and it draws on an
# independent ChatGPT Plus quota, not Google's (agy) or Sonnet's (this
# session) -- ported from ketosense's run_agent.sh 2026-09-09, no aria-
# specific track record yet, treat its first few real runs as calibration.
#
# Guards against nested delegation: if a delegated agent tries to call this
# script again, it exits immediately instead of recursing.
# Refuses to run in the main checkout (cron executes from it); run from a linked worktree.

set -uo pipefail

if [ -n "${ORCHESTRATOR_AGENT_RUNNING:-}" ]; then
  echo "ERROR: run_agent.sh called from inside a delegated agent (nested delegation blocked)." >&2
  echo "The agent should implement the task directly, not re-delegate." >&2
  exit 1
fi

# Observation 0129: cron runs the ARIA wrappers from the main checkout, so any
# uncommitted edit a delegated agent makes there is live at the next cron fire.
# Delegated jobs must run from a linked worktree:
#   git worktree add .claude/worktrees/<name> -b <branch> main
# RUN_AGENT_ALLOW_LIVE_CHECKOUT=1 overrides this, for read-only research prompts only.
GIT_TOP="$(git rev-parse --show-toplevel 2>/dev/null || true)"
GIT_COMMON="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
if [ -n "$GIT_TOP" ] && [ "$GIT_COMMON" = "$GIT_TOP/.git" ]; then
  if [ "${RUN_AGENT_ALLOW_LIVE_CHECKOUT:-}" = "1" ]; then
    echo "WARNING: delegating in the live checkout $GIT_TOP (RUN_AGENT_ALLOW_LIVE_CHECKOUT=1). Read-only tasks only." >&2
  else
    echo "ERROR: run_agent.sh refuses to delegate in the live checkout $GIT_TOP (cron runs from it)." >&2
    echo "Create a worktree and run from there: git worktree add .claude/worktrees/<name> -b <branch> main" >&2
    exit 2
  fi
fi

AGY_MODELS=(
  "gemini-3.8-flash-low"
  "gemini-3.8-flash-medium"
  "gemini-3.8-flash-high"
  "gemini-3.7-flash-low"
  "gemini-3.7-flash-medium"
  "gemini-3.7-flash-high"
  "gemini-3.6-flash-low"
  "gemini-3.6-flash-medium"
  "gemini-3.6-flash-high"
  "gemini-3.1-pro-low"
  "gemini-3.1-pro-high"
  "gpt-oss-120b-medium"
  "claude-sonnet-4-6"
  "claude-opus-4-6-thinking"
)
# codex's model id itself is fixed by ~/.codex/config.toml (not overridable
# per-call the way opencode/agy swap model ids) -- these three values select
# model_reasoning_effort instead.
CODEX_MODELS=(
  "low"
  "medium"
  "high"
)

# opencode disabled per explicit 2026-09-15 instruction: gemini (agy) and
# codex only. agy is the default (opencode's free-tier general-purpose role
# now falls to it); codex stays opt-in (sandboxed, no network egress).
BACKEND="agy"
MODEL=""
PROMPT=""

usage() {
  echo "Usage: ./run_agent.sh [--backend agy|codex] [--model <id>] \"<prompt>\"" >&2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --backend)
      if [ $# -lt 2 ]; then
        echo "ERROR: --backend requires a value." >&2
        usage; exit 2
      fi
      BACKEND="$2"; shift 2 ;;
    --backend=*)
      BACKEND="${1#*=}"; shift ;;
    --model)
      if [ $# -lt 2 ]; then
        echo "ERROR: --model requires a value." >&2
        usage; exit 2
      fi
      MODEL="$2"; shift 2 ;;
    --model=*)
      MODEL="${1#*=}"; shift ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      if [ -n "$PROMPT" ]; then
        echo "ERROR: unexpected extra argument: $1" >&2
        usage
        exit 2
      fi
      PROMPT="$1"; shift ;;
  esac
done

if [ -z "$PROMPT" ]; then
  echo "ERROR: no prompt given." >&2
  usage
  exit 2
fi

# trail (Trail-code, formerly graft) is session-scoped, not repo-scoped — a delegated backend (opencode/
# agy/codex, each its own process) has zero visibility into this session's
# context and will default to grep/rg unless explicitly told to use trail.
# Structural fix instead of relying on the caller to remember the line every
# time: auto-prepend it whenever this repo is trail- or graft-indexed and the caller
# hasn't already mentioned trail or graft themselves.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if { [ -f "$SCRIPT_DIR/.trail/cache/INDEX.md" ] || [ -f "$SCRIPT_DIR/graft/INDEX.md" ]; } && [[ "$PROMPT" != *trail* ]] && [[ "$PROMPT" != *graft* ]]; then
  PROMPT="This repo is indexed by trail (Trail-code, formerly graft) — use \`trail ask \"<question>\" --source\`, \`trail grep \"<literal>\"\`, \`trail skeleton <file>\`, \`trail callers <symbol>\` for ALL code search/understanding. Do NOT use grep/rg for locating or understanding code — only trail.

$PROMPT"
fi

case "$BACKEND" in
  opencode)
    echo "ERROR: opencode backend disabled (2026-09-15) -- use --backend agy or --backend codex." >&2
    exit 2 ;;
  agy)      ALLOWED=("${AGY_MODELS[@]}");      DEFAULT_MODEL="gemini-3.8-flash-high" ;;
  codex)    ALLOWED=("${CODEX_MODELS[@]}");    DEFAULT_MODEL="medium" ;;
  *)
    echo "ERROR: unknown backend '$BACKEND' (expected: agy, codex)." >&2
    exit 2 ;;
esac

[ -z "$MODEL" ] && MODEL="$DEFAULT_MODEL"

MATCHED=0
for m in "${ALLOWED[@]}"; do
  if [ "$m" = "$MODEL" ]; then MATCHED=1; break; fi
done
if [ "$MATCHED" -ne 1 ]; then
  echo "ERROR: model '$MODEL' is not allowed for backend '$BACKEND'." >&2
  echo "Allowed models for $BACKEND:" >&2
  printf '  %s\n' "${ALLOWED[@]}" >&2
  exit 2
fi

echo "Delegating to backend=$BACKEND model=$MODEL"
echo "Task: $PROMPT"

# Marks the child process as an agent run, so a nested call sees the guard above.
export ORCHESTRATOR_AGENT_RUNNING=1

case "$BACKEND" in
  agy)
    # agy's `--model` flag is ignored by `agy --print` (verified: cli.log always shows
    # "Propagating selected model override to backend" using the *persisted* model,
    # never the flag value). The only thing that actually selects the model is the
    # "model" field in its settings.json. So: swap it in, run, always swap the
    # original back out — even on failure/interrupt — and serialize with flock so
    # concurrent run_agent.sh calls can't stomp each other's model selection.
    AGY_SETTINGS="$HOME/.gemini/antigravity-cli/settings.json"
    AGY_LOCK="$HOME/.gemini/antigravity-cli/.settings.lock"

    if ! command -v jq >/dev/null 2>&1; then
      echo "ERROR: agy backend needs jq (model swap in settings.json); jq not on PATH." >&2
      exit 3
    fi
    if [ ! -f "$AGY_SETTINGS" ]; then
      echo "ERROR: agy settings file not found at $AGY_SETTINGS" >&2
      exit 3
    fi

    exec 9>"$AGY_LOCK"
    flock 9

    ORIGINAL_MODEL="$(jq -r '.model' "$AGY_SETTINGS")"
    if [ -z "$ORIGINAL_MODEL" ] || [ "$ORIGINAL_MODEL" = "null" ]; then
      echo "ERROR: no '.model' field in $AGY_SETTINGS; refusing to swap." >&2
      exit 3
    fi
    restore_model() {
      jq --arg m "$ORIGINAL_MODEL" '.model = $m' "$AGY_SETTINGS" > "$AGY_SETTINGS.tmp" \
        && mv "$AGY_SETTINGS.tmp" "$AGY_SETTINGS"
    }
    # EXIT alone isn't reliably enough: a SIGINT/SIGTERM during the long-
    # running (up to 30m) agy call below can terminate the script before
    # the EXIT trap runs, leaving settings.json on the temporarily-swapped
    # model -- every later agy call anywhere, not just this script, then
    # runs on the wrong model until someone notices. restore_model() is
    # idempotent (writes the same original value again), safe to run twice
    # if EXIT still also fires.
    trap restore_model EXIT
    trap 'restore_model; exit 130' INT
    trap 'restore_model; exit 143' TERM
    trap 'restore_model; exit 129' HUP

    # Without set -e (this script uses -uo pipefail only), a failed jq or mv
    # here would otherwise just fall through to the agy call below with the
    # requested model never actually swapped in -- silently running on
    # whatever model settings.json already had (CodeRabbit finding,
    # 2026-09-17). restore_model is already trapped above, so exiting here
    # still restores the original value.
    if ! jq --arg m "$MODEL" '.model = $m' "$AGY_SETTINGS" > "$AGY_SETTINGS.tmp" \
      || ! mv "$AGY_SETTINGS.tmp" "$AGY_SETTINGS"; then
      rm -f "$AGY_SETTINGS.tmp"
      echo "ERROR: failed to select agy model '$MODEL' in $AGY_SETTINGS." >&2
      exit 3
    fi

    # NOTE: agy's flag parser is order-sensitive — any flag placed *after* --print
    # gets mis-swallowed (observed: --dangerously-skip-permissions after --print
    # made agy treat the flag name itself as the prompt). --print must be last.
    agy --dangerously-skip-permissions \
      --add-dir "$PWD" \
      --print-timeout 30m \
      --print \
      "$PROMPT"
    STATUS=$?

    exit "$STATUS"
    ;;
  codex)
    # -s workspace-write: real sandbox (writes confined to -C's dir), not a
    # full bypass -- still runs to completion unattended, no approval
    # prompts, same as the other two backends.
    # network_access defaults to false (verified 2026-09-09: curl inside this
    # sandbox fails DNS resolution, exit 6; a Playwright-launched Chromium
    # can't even start -- syscall blocked before it gets to networking).
    # Overridable per-call via CODEX_NETWORK_ACCESS=true when agy's quota is
    # exhausted and this backend needs to do real web research instead of
    # pure code edits (2026-09-09) -- know what this trades away: the
    # sandbox no longer blocks outbound network for anything the delegated
    # agent runs, same exposure agy already has. Default stays false; this
    # is an explicit, deliberate opt-in per call, not a new default.
    CODEX_NETWORK_ACCESS="${CODEX_NETWORK_ACCESS:-false}"
    exec codex exec \
      -C "$PWD" \
      -s workspace-write \
      -c sandbox_workspace_write.network_access="$CODEX_NETWORK_ACCESS" \
      -c model_reasoning_effort="$MODEL" \
      "$PROMPT"
    ;;
esac
