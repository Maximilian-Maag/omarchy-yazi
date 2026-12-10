#!/bin/bash
# End to end: the launcher, the installer's symlink, and the desktop entry — over a stubbed terminal.
#
# No compositor and no terminal here: `uwsm-app` and `xdg-terminal-exec` are stubs that record their argv,
# which is exactly what this plugin is responsible for. Whether the *terminal* then runs yazi is the
# desktop's contract (a `Terminal=true` entry), and that contract is asserted from the installed desktop
# file when yazi is installed.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
LAUNCHER="$REPO/bin/omarchy-launch-yazi"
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
check_absent() {
  if [[ $3 != *"$2"* ]]; then
    pass=$((pass + 1)); printf '  ok    %s\n' "$1"
  else
    fail=$((fail + 1)); printf '  FAIL  %s\n        unwanted: %s\n        in:       %s\n' "$1" "$2" "$3"
  fi
}

FAKEBIN="$TMP/fakebin"
LOG="$TMP/launch.log"
mkdir -p "$FAKEBIN"

stub() {  # stub <name> [body]
  local name="$1" body="${2:-}"
  {
    printf '#!/bin/bash\nprintf "%s %%s\\n" "$*" >> "%s"\n' "$name" "$LOG"
    printf '%s\n' "$body"
  } > "$FAKEBIN/$name"
  chmod +x "$FAKEBIN/$name"
}

# `uwsm-app -- <command>` hands over to the command, which is what the launcher is judged on.
stub uwsm-app 'shift; [[ ${1:-} == -- ]] && shift; exec "$@"'
stub xdg-terminal-exec 'exit 0'
stub yazi 'exit 0'
stub omarchy 'exit 0'
stub hyprctl 'exit 0'

# `xdg-mime` as a small state machine (`default` writes, `query` reads), seeded with the post-install answer
# so the installed CLI's own status output can be asserted for real.
MIME_STATE="$TMP/mime-default"
printf 'yazi.desktop\n' > "$MIME_STATE"
cat > "$FAKEBIN/xdg-mime" <<STUB
#!/bin/bash
printf '%s %s\n' "xdg-mime" "\$*" >> "$LOG"
if [[ \${1:-} == default ]]; then
  printf '%s\n' "\$2" > "$MIME_STATE"
elif [[ \${1:-} == query ]]; then
  cat "$MIME_STATE"
fi
exit 0
STUB
chmod +x "$FAKEBIN/xdg-mime"

HOME_DIR="$TMP/home"
mkdir -p "$HOME_DIR"

# The CLI's shebang resolves through `python3`; this test owns which one that is, so a version manager in
# the developer's PATH cannot decide whether the plugin works.
PYBIN="$TMP/pybin"
mkdir -p "$PYBIN"
ln -sf /usr/bin/python3 "$PYBIN/python3"

launch() {  # launch [args...]
  : > "$LOG"
  PATH="$FAKEBIN:$PATH" HOME="$HOME_DIR" bash "$LAUNCHER" "$@"
}

printf 'end to end: the launcher\n'

launch
check "the launcher succeeds" "0" "$?"
argv="$(grep '^xdg-terminal-exec' "$LOG")"
check_contains "it opens a terminal through the desktop's own launcher" "xdg-terminal-exec" "$argv"
check_contains "with this plugin's app-id" "org.omarchy.yazi" "$argv"
check_contains "and a title the bar can show" "--title=Yazi" "$argv"
check_contains "in the home directory, where a file manager belongs" "--dir=$HOME_DIR" "$argv"
check_contains "running yazi, and nothing else" "-- yazi" "$argv"
check_absent "not a hardcoded terminal" "foot" "$argv"

# The cwd mode asks Omarchy where the active terminal is; the stub answers with a directory.
mkdir -p "$TMP/project"
printf '#!/bin/bash\nprintf "%%s\\n" "%s"\n' "$TMP/project" > "$FAKEBIN/omarchy-cmd-terminal-cwd"
chmod +x "$FAKEBIN/omarchy-cmd-terminal-cwd"
launch --cwd
check_contains "the cwd mode opens where the terminal stands" "--dir=$TMP/project" \
      "$(grep '^xdg-terminal-exec' "$LOG")"
check_contains "and still opens yazi" "-- yazi" "$(grep '^xdg-terminal-exec' "$LOG")"

# On a box without that helper (a bare Hyprland session), the home directory is the honest fallback.
rm -f "$FAKEBIN/omarchy-cmd-terminal-cwd"
launch --cwd
check_contains "with no Omarchy helper it falls back to home" "--dir=$HOME_DIR" \
      "$(grep '^xdg-terminal-exec' "$LOG")"

# A path argument is what `%f` in the desktop entry passes: `xdg-open ~/Downloads` must open *Downloads*,
# not the home directory with the argument quietly dropped (which is what it did before this was written).
mkdir -p "$TMP/Downloads"
launch "$TMP/Downloads"
check_contains "a directory argument is opened as given" "--dir=$TMP/Downloads" \
      "$(grep '^xdg-terminal-exec' "$LOG")"

# A *file* argument means the directory holding it — that is what "show in folder" means.
printf 'notes\n' > "$TMP/Downloads/notes.txt"
launch "$TMP/Downloads/notes.txt"
check_contains "a file argument opens its directory" "--dir=$TMP/Downloads" \
      "$(grep '^xdg-terminal-exec' "$LOG")"

# An argument that does not exist is not silently ignored: it says so, and opens home.
: > "$LOG"
err="$(launch "$TMP/no-such-dir" 2>&1 >/dev/null)"
check_contains "an argument that is not there is reported" "does not exist" "$err"
check_contains "and the home directory is opened instead" "--dir=$HOME_DIR" \
      "$(grep '^xdg-terminal-exec' "$LOG")"
check_contains "with the reason on stderr, not in the desktop's face" "$TMP/no-such-dir" "$err"

# A caller that waits for the command it ran must not wait for the *window*: xdg-open's generic path runs
# an entry's Exec with `env` and waits (measured on this machine, while the home folder was still
# ~/Dokumente: `timeout 10 xdg-open ~/Dokumente` returned
# 124 while the window was open), and it assumes a file manager that daemonises the way Nautilus does. The
# entry therefore passes --detach, and the terminal here takes long enough that waiting for it is visible.
stub xdg-terminal-exec 'sleep 2'
: > "$LOG"
started=$(date +%s%N)
PATH="$FAKEBIN:$PATH" HOME="$HOME_DIR" bash "$LAUNCHER" --detach "$TMP/Downloads"
detached_rc=$?
elapsed_ms=$(( ($(date +%s%N) - started) / 1000000 ))
check "the detached launcher succeeds" "0" "$detached_rc"
if (( elapsed_ms < 1000 )); then returned_at_once=yes; else returned_at_once=no; fi
check "and returns without waiting for the terminal it started" "yes" "$returned_at_once"
for _ in {1..80}; do grep -q '^xdg-terminal-exec' "$LOG" && break; sleep 0.05; done
check_contains "the detached copy opens the directory it was given" "--dir=$TMP/Downloads" \
      "$(grep '^xdg-terminal-exec' "$LOG")"
check_contains "and runs yazi the same way the foreground route does" "-- yazi" \
      "$(grep '^xdg-terminal-exec' "$LOG")"
stub xdg-terminal-exec 'exit 0'

printf 'end to end: the installed chain\n'

# Install into a throwaway HOME and run the *installed* launcher, so what is exercised is the object the
# binding actually calls (a symlink on PATH), not the checkout's file next to it.
BIN="$TMP/bin"
CFG="$TMP/config"
STATE="$TMP/state"
mkdir -p "$BIN" "$CFG/hypr" "$STATE/omarchy/current"
printf -- '-- hyprland\n' > "$CFG/hypr/hyprland.lua"
mkdir -p "$TMP/themes/t"
printf 'mode = "dark"\naccent = "#ffcc00"\n' > "$TMP/themes/t/colors.toml"
ln -sfn "$TMP/themes/t" "$STATE/omarchy/current/theme"

PATH="$FAKEBIN:$PYBIN:$PATH" HOME="$HOME_DIR" XDG_CONFIG_HOME="$CFG" XDG_STATE_HOME="$STATE" \
  OMARCHY_YAZI_BIN="$BIN" bash "$REPO/install.sh" > "$TMP/install.out" 2>&1

check "the installed launcher is on the user's PATH directory" "yes" \
      "$([[ -x $BIN/omarchy-launch-yazi ]] && echo yes || echo no)"
: > "$LOG"
PATH="$FAKEBIN:$BIN:$PYBIN:$PATH" HOME="$HOME_DIR" "$BIN/omarchy-launch-yazi"
check_contains "the installed launcher opens yazi the same way" "-- yazi" \
      "$(grep '^xdg-terminal-exec' "$LOG")"

: > "$LOG"
# The version the CLI must answer with is read from the manifest, so a release does not have to edit this
# test too; the non-empty guard keeps the check from passing vacuously if the manifest cannot be read.
WANT_VERSION="$(sed -n 's/^[[:space:]]*"version":[[:space:]]*"\([^"]*\)".*/\1/p' "$REPO/manifest.json" | head -1)"
check "the manifest names a version" "${WANT_VERSION:+nonempty}" "nonempty"
out="$(PATH="$FAKEBIN:$BIN:$PYBIN:$PATH" HOME="$HOME_DIR" XDG_CONFIG_HOME="$CFG" XDG_STATE_HOME="$STATE" \
       "$BIN/omarchy-yazi" --version 2>&1)"
check_contains "the installed CLI answers for itself" "$WANT_VERSION" "$out"

out="$(PATH="$FAKEBIN:$BIN:$PYBIN:$PATH" HOME="$HOME_DIR" XDG_CONFIG_HOME="$CFG" XDG_STATE_HOME="$STATE" \
       "$BIN/omarchy-yazi" status 2>&1)"
check_contains "and reports the desktop it is installed on" "opening a folder: yazi.desktop" "$out"
check_contains "the flavor it generated is current" "current" "$out"

printf 'end to end: the desktop entry\n'

# The claim "a folder opens in yazi" rests on yazi's own desktop entry: `Terminal=true` (so a terminal is
# started) and the directory mime type. Asserted from the installed file when there is one.
ENTRY="/usr/share/applications/yazi.desktop"
if [[ -f $ENTRY ]]; then
  check_contains "yazi's desktop entry runs in a terminal" "Terminal=true" "$(cat "$ENTRY")"
  check_contains "and claims directories" "inode/directory" "$(cat "$ENTRY")"
  check_contains "and its Exec is yazi itself" "Exec=yazi" "$(cat "$ENTRY")"
else
  printf '  note  yazi is not installed here, so its desktop entry cannot be asserted\n'
  printf '        (install it with: omarchy pkg add yazi)\n'
fi

printf 'end to end: %d passed, %d failed\n' "$pass" "$fail"
(( fail == 0 ))
