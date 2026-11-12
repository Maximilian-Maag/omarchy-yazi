#!/bin/bash
# The theme-set hook's contract: one job, never overruling a choice, never failing a theme change.
#
# `omarchy hook install` copies the file into the hooks directory under its basename, so the hook cannot
# find the plugin by looking next to itself — and it must still work when it is the only thing that is
# installed, when the theme is half-applied, and when the CLI refuses.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
HOOK="$REPO/hooks/yazi-theme-set"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

pass=0
fail=0
check() {
  if [[ $2 == "$3" ]]; then
    pass=$((pass + 1)); printf '  ok    %s\n' "$1"
  else
    fail=$((fail + 1)); printf '  FAIL  %s\n        expected: %s\n        actual:   %s\n' "$1" "$2" "$3"
  fi
}
check_contains() {
  if [[ $3 == *"$2"* ]]; then
    pass=$((pass + 1)); printf '  ok    %s\n' "$1"
  else
    fail=$((fail + 1)); printf '  FAIL  %s\n        wanted: %s\n        in:     %s\n' "$1" "$2" "$3"
  fi
}

LOG="$TMP/cli.log"
PLUGIN="$TMP/plugin"
mkdir -p "$PLUGIN/bin"
cat > "$PLUGIN/bin/omarchy-yazi" <<CLI
#!/bin/bash
printf '%s\n' "\$*" >> "$LOG"
exit \${FAKE_CLI_EXIT:-0}
CLI
chmod +x "$PLUGIN/bin/omarchy-yazi"

# A HOME with nothing in it, so the hook cannot find the developer's own checkout by accident.
EMPTY_HOME="$TMP/home"
mkdir -p "$EMPTY_HOME"

run_hook() {
  : > "$LOG"
  HOME="$EMPTY_HOME" OMARCHY_YAZI_DIR="$PLUGIN" bash "$HOOK" "$@"
}

printf 'theme-set hook\n'

run_hook "Yellow on Black"; code=$?
check "the hook succeeds" "0" "$code"
check "it asks the CLI to regenerate the theme" "theme" "$(cat "$LOG")"

run_hook "Yellow on Black" >/dev/null 2>&1
check "it passes no flags at all — an unattended hook may not overrule anything" "theme" "$(cat "$LOG")"

run_hook; code=$?
check "no theme argument is not an error" "0" "$code"
check "and nothing is run" "" "$(cat "$LOG")"

run_hook ""; code=$?
check "an empty theme argument is not an error either" "0" "$code"
check "and nothing is run" "" "$(cat "$LOG")"

: > "$LOG"
out="$(HOME="$EMPTY_HOME" OMARCHY_YAZI_DIR="$TMP/nowhere" bash "$HOOK" "Yellow on Black" 2>&1)"; code=$?
check "a plugin that is not there is not an error" "0" "$code"
check "and nothing is run" "" "$(cat "$LOG")"
check "and nothing is attempted either — no complaint about a missing binary" "" "$out"

: > "$LOG"
FAKE_CLI_EXIT=4 HOME="$EMPTY_HOME" OMARCHY_YAZI_DIR="$PLUGIN" bash "$HOOK" "Yellow on Black"; code=$?
check "a refusal from the CLI does not fail the theme change" "0" "$code"
check_contains "but the CLI was still asked" "theme" "$(cat "$LOG")"

printf 'theme-set hook: %d passed, %d failed\n' "$pass" "$fail"
(( fail == 0 ))
