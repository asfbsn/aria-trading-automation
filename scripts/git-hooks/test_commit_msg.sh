#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK_SRC="$SCRIPT_DIR/commit-msg"

if [ ! -f "$HOOK_SRC" ]; then
    echo "FAIL: Hook source not found at $HOOK_SRC" >&2
    exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

REPO_DIR="$TMP_DIR/repo"
HOOKS_DIR="$TMP_DIR/hooks"

mkdir -p "$REPO_DIR" "$HOOKS_DIR"
cp "$HOOK_SRC" "$HOOKS_DIR/commit-msg"
chmod +x "$HOOKS_DIR/commit-msg"

cd "$REPO_DIR"
git init -q
git config user.name "Test Committer"
git config user.email "test@example.com"
git config core.hooksPath "$HOOKS_DIR"

git commit --allow-empty -m "root" -q
git tag root

reset_case() {
    git reset --hard root -q
    git clean -fdqx -q
}

failed=0

# a. 2 .py files staged, plain message: commit succeeds.
reset_case
touch a.py b.py
git add a.py b.py
if git commit -m "plain message" >/dev/null 2>&1; then
    echo "PASS: a. 2 .py files staged, plain message: commit succeeds"
else
    echo "FAIL: a. 2 .py files staged, plain message: commit succeeds"
    failed=$((failed + 1))
fi

# b. 3 .py files staged, plain message: commit is rejected.
reset_case
touch a.py b.py c.py
git add a.py b.py c.py
if ! git commit -m "plain message" >/dev/null 2>&1; then
    echo "PASS: b. 3 .py files staged, plain message: commit is rejected"
else
    echo "FAIL: b. 3 .py files staged, plain message: commit is rejected"
    failed=$((failed + 1))
fi

# c. 3 .py files staged, message has a line Delegate-Job: logs/agy-123.log: commit succeeds.
reset_case
touch a.py b.py c.py
git add a.py b.py c.py
msg=$(cat <<'EOF'
Multi-file feature

Delegate-Job: logs/agy-123.log
EOF
)
if git commit -m "$msg" >/dev/null 2>&1; then
    echo "PASS: c. 3 .py files staged, message has a line Delegate-Job: logs/agy-123.log: commit succeeds"
else
    echo "FAIL: c. 3 .py files staged, message has a line Delegate-Job: logs/agy-123.log: commit succeeds"
    failed=$((failed + 1))
fi

# d. 3 .md docs under docs/ plus 2 .py files staged: commit succeeds.
reset_case
mkdir -p docs
touch docs/1.md docs/2.md docs/3.md a.py b.py
git add docs/1.md docs/2.md docs/3.md a.py b.py
if git commit -m "plain message" >/dev/null 2>&1; then
    echo "PASS: d. 3 .md docs under docs/ plus 2 .py files staged: commit succeeds"
else
    echo "FAIL: d. 3 .md docs under docs/ plus 2 .py files staged: commit succeeds"
    failed=$((failed + 1))
fi

# e. 2 .py files plus prompts/x.md staged: commit is rejected (prompts count as code).
reset_case
mkdir -p prompts
touch a.py b.py prompts/x.md
git add a.py b.py prompts/x.md
if ! git commit -m "plain message" >/dev/null 2>&1; then
    echo "PASS: e. 2 .py files plus prompts/x.md staged: commit is rejected (prompts count as code)"
else
    echo "FAIL: e. 2 .py files plus prompts/x.md staged: commit is rejected (prompts count as code)"
    failed=$((failed + 1))
fi

# f. 3 .sh files staged, message has Delegate-Job: with nothing after it: commit is rejected.
reset_case
touch a.sh b.sh c.sh
git add a.sh b.sh c.sh
msg=$(cat <<'EOF'
Shell scripts update

Delegate-Job:
EOF
)
if ! git commit -m "$msg" >/dev/null 2>&1; then
    echo "PASS: f. 3 .sh files staged, message has Delegate-Job: with nothing after it: commit is rejected"
else
    echo "FAIL: f. 3 .sh files staged, message has Delegate-Job: with nothing after it: commit is rejected"
    failed=$((failed + 1))
fi

# g. 3 .py files staged where one file name contains a space, plain message: commit is rejected.
reset_case
touch "file with space.py" a.py b.py
git add "file with space.py" a.py b.py
if ! git commit -m "plain message" >/dev/null 2>&1; then
    echo "PASS: g. 3 .py files staged where one file name contains a space, plain message: commit is rejected"
else
    echo "FAIL: g. 3 .py files staged where one file name contains a space, plain message: commit is rejected"
    failed=$((failed + 1))
fi

if [ "$failed" -ne 0 ]; then
    echo "$failed test(s) failed." >&2
    exit 1
fi

exit 0
