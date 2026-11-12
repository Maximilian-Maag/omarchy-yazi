#!/bin/bash
# The installer's contract, in a throwaway HOME with the desktop's own commands stubbed.
#
# What is being checked is not "does it print something" but the things an install does that a user only
# notices later: which files it wrote, which it left alone, and what it says it cannot undo.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
INSTALL="$REPO/install.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

pass=0
fail=0

check() {  # check <name> <expected> <actual>
  if [[ $2 == "$3" ]]; then
    pass=$((pass + 1)); printf '  ok    %s\n' "$1"
  else
    fail=$((fail + 1)); printf '  FAIL  %s\n        expected: %s\n        actual:   %s\n' "$1" "$2" "$3"
  fi
}

check_contains() {  # check_contains <name> <needle> <haystack>
  if [[ $3 == *"$2"* ]]; then
    pass=$((pass + 1)); printf '  ok    %s\n' "$1"
  else
    fail=$((fail + 1)); printf '  FAIL  %s\n        wanted: %s\n        in:     %s\n' "$1" "$2" "$3"
  fi
}

check_absent() {  # check_absent <name> <needle> <haystack>
  if [[ $3 != *"$2"* ]]; then
    pass=$((pass + 1)); printf '  ok    %s\n' "$1"
  else
    fail=$((fail + 1)); printf '  FAIL  %s\n        unwanted: %s\n        in:       %s\n' "$1" "$2" "$3"
  fi
}

# ── the fake desktop ─────────────────────────────────────────────────────────────────────────────
FAKEBIN="$TMP/fakebin"
LOG="$TMP/desktop.log"
mkdir -p "$FAKEBIN"

stub() {  # stub <name> [body]
  local name="$1" body="${2:-}"
  {
    printf '#!/bin/bash\nprintf "%s %%s\\n" "$*" >> "%s"\n' "$name" "$LOG"
    printf '%s\n' "$body"
  } > "$FAKEBIN/$name"
  chmod +x "$FAKEBIN/$name"
}

stub omarchy 'exit 0'
stub hyprctl 'exit 0'
stub uwsm-app 'exit 0'
stub xdg-terminal-exec 'exit 0'
stub yazi 'if [[ ${1:-} == --version ]]; then printf "Yazi\n    Version: 26.9.1\n"; fi; exit 0'

# `xdg-mime` is a small state machine here, because the installer's own status output depends on what the
# desktop *now* says: `default` writes the answer, `query` reads it back. That is what the real command
# does, and it is what makes "the install ends by reporting the folder opens in yazi" a real assertion.
MIME_STATE="$TMP/mime-default"
printf 'org.gnome.Nautilus.desktop\n' > "$MIME_STATE"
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

HOME="$TMP/home"
CFG="$TMP/config"
STATE="$TMP/state"
BIN="$TMP/bin"
DATA="$TMP/data"
mkdir -p "$HOME" "$CFG/hypr" "$STATE" "$BIN"

# The CLI's shebang is `#!/usr/bin/env python3`, and this test owns which python3 that resolves to: a
# version manager in the developer's PATH is not part of what is being tested here, and letting it decide
# would make this suite fail on a machine whose toolchain is unhappy rather than on a plugin that is.
PYBIN="$TMP/pybin"
mkdir -p "$PYBIN"
if [[ -x /usr/bin/python3 ]]; then
  ln -sf /usr/bin/python3 "$PYBIN/python3"
else
  ln -sf "$(command -v python3 | head -1)" "$PYBIN/python3"
fi

# The applied theme, exactly as Omarchy keeps it: a link from `current/theme` into the theme's own dir.
mkdir -p "$TMP/themes/yellow-on-black"
printf 'mode = "dark"\naccent = "#ffcc00"\nbackground = "#000000"\nforeground = "#ffd700"\n' \
  > "$TMP/themes/yellow-on-black/colors.toml"
mkdir -p "$STATE/omarchy/current"
ln -sfn "$TMP/themes/yellow-on-black" "$STATE/omarchy/current/theme"

# A Hyprland config that is already the user's, with content of their own in it.
printf -- '-- my own hyprland.lua\nhl.monitor({ output = "eDP-1" })\n' > "$CFG/hypr/hyprland.lua"

# The hook directory the uninstall path looks for, so that branch is exercised too.
mkdir -p "$CFG/omarchy/hooks/theme-set.d"
printf '#!/bin/bash\n' > "$CFG/omarchy/hooks/theme-set.d/yazi-theme-set"

run_install() {
  : > "$LOG"
  PATH="$FAKEBIN:$PYBIN:$PATH" HOME="$HOME" XDG_CONFIG_HOME="$CFG" XDG_STATE_HOME="$STATE" \
    XDG_DATA_HOME="$DATA" OMARCHY_YAZI_BIN="$BIN" bash "$INSTALL" "$@"
}

printf 'installer contract\n'

out="$(run_install 2>&1)"; code=$?
check "installing succeeds" "0" "$code"
check "the CLI is linked into the user bin directory" "$REPO/bin/omarchy-yazi" \
      "$(readlink -f "$BIN/omarchy-yazi")"
check "the launcher is linked too" "$REPO/bin/omarchy-launch-yazi" \
      "$(readlink -f "$BIN/omarchy-launch-yazi")"
check_contains "the folder mime type is claimed for yazi" \
      "xdg-mime default yazi.desktop inode/directory" "$(cat "$LOG")"
check_contains "the bindings fragment is copied into the Hyprland config" \
      "SUPER + SHIFT + F" "$(cat "$CFG/hypr/yazi-bindings.lua" 2>/dev/null)"
check "the copied fragment is the shipped one" "yes" \
      "$([[ $(cmp -s "$CFG/hypr/yazi-bindings.lua" "$REPO/bin/bindings.lua")$? == 0 ]] && echo yes || echo no)"
check "the require line is added once" "1" \
      "$(grep -c 'require("hypr.yazi-bindings")' "$CFG/hypr/hyprland.lua")"
check_contains "the user's own config survives" "-- my own hyprland.lua" \
      "$(cat "$CFG/hypr/hyprland.lua")"
check_contains "the theme hook is installed through omarchy" \
      "omarchy hook install theme-set" "$(cat "$LOG")"
check_contains "the flavor is generated" "# generated by omarchy-yazi" \
      "$(cat "$CFG/yazi/flavors/omarchy.yazi/flavor.toml" 2>/dev/null)"
check_contains "the generated flavor carries the theme's accent" "#ffcc00" \
      "$(cat "$CFG/yazi/flavors/omarchy.yazi/flavor.toml" 2>/dev/null)"
check_contains "the flavor is selected in theme.toml" 'dark = "omarchy"' \
      "$(cat "$CFG/yazi/theme.toml" 2>/dev/null)"
check_contains "Hyprland is reloaded so the binding exists" "hyprctl reload" "$(cat "$LOG")"
check_contains "the install finishes by reporting its own status" "opening a folder: yazi.desktop" "$out"

# A file that is not our link is replaced by the install (and only uninstall is careful about foreign files).
# `rm` first, and that is load-bearing: `$BIN/omarchy-yazi` is a *symlink into this checkout* at this point,
# so writing through it would rewrite the plugin's own source. The guard below catches exactly that.
rm -f "$BIN/omarchy-yazi"
printf 'not a link\n' > "$BIN/omarchy-yazi"
run_install >/dev/null 2>&1
check "an existing non-link is replaced by ours" "$REPO/bin/omarchy-yazi" \
      "$(readlink -f "$BIN/omarchy-yazi")"
check "and it is a link now" "yes" "$([[ -L $BIN/omarchy-yazi ]] && echo yes || echo no)"
check "the checkout's own CLI is untouched by this test" "#!/usr/bin/env python3" \
      "$(head -1 "$REPO/bin/omarchy-yazi")"

# A *symlink* that points somewhere else is replaced too: it is a link, but not ours. (This is the branch
# that distinguishes "is a link" from "is a link to us" — with the second half of that test inverted, a link
# to somebody else's copy would be reported as already installed and left pointing at it.)
ln -sfn /bin/true "$BIN/omarchy-yazi"
run_install >/dev/null 2>&1
check "a link to something else is repointed at ours" "$REPO/bin/omarchy-yazi" \
      "$(readlink -f "$BIN/omarchy-yazi")"

# The desktop entry: installed into the *user's* data directory, which is what puts it in front of the
# package's Terminal=true entry for every caller (xdg-open does not honour that flag — see the regression
# test and docs/VERIFICATION.md).
rm -f "$DATA/applications/yazi.desktop"
out="$(run_install 2>&1)"
check_contains "the desktop entry is installed for this user" "installed yazi.desktop" "$out"
check "at the path the desktop searches first" "yes" \
      "$([[ -f $DATA/applications/yazi.desktop ]] && echo yes || echo no)"
check "it runs the launcher rather than yazi directly" "1" \
      "$(grep -c '^Exec=omarchy-launch-yazi %f$' "$DATA/applications/yazi.desktop")"
check "and spawns the terminal itself" "1" \
      "$(grep -c '^Terminal=false$' "$DATA/applications/yazi.desktop")"
check "a second install does not rewrite it" "1" \
      "$(run_install 2>&1 | grep -c 'already installed')"

# A file that is not ours at that path is left alone, and the install says what that costs.
printf '[Desktop Entry]\nExec=yazi %%f\nTerminal=true\n' > "$DATA/applications/yazi.desktop"
out="$(run_install 2>&1)"
check_contains "a foreign entry is left alone" "is not ours" "$out"
check_contains "and the install spells out what that breaks" "xdg-open" "$out"
rm -f "$DATA/applications/yazi.desktop"
run_install >/dev/null 2>&1

# The desktop's own commands must not chatter into the installer's report: `hyprctl reload` is redirected,
# and a stub that writes to stderr proves it.
cat > "$FAKEBIN/hyprctl" <<STUB
#!/bin/bash
printf '%s %s\n' "hyprctl" "\$*" >> "$LOG"
printf 'hyprctl: something alarming\n' >&2
exit 0
STUB
chmod +x "$FAKEBIN/hyprctl"
out="$(run_install 2>&1)"
check_absent "the desktop's stderr does not leak into the install report" "something alarming" "$out"
check_absent "a successful install does not warn about the flavor it just generated" \
      "could not generate the flavor yet" "$out"

# …and when the reload fails, that IS said, because the binding will not exist until it is run.
cat > "$FAKEBIN/hyprctl" <<STUB
#!/bin/bash
printf '%s %s\n' "hyprctl" "\$*" >> "$LOG"
exit 1
STUB
chmod +x "$FAKEBIN/hyprctl"
out="$(run_install 2>&1)"; code=$?
check "a failed reload does not fail the install" "0" "$code"
check_contains "but it is reported, with the fix" "hyprctl reload failed" "$out"
stub hyprctl 'exit 0'

# Re-running must not duplicate the require line (an install is also an update).
run_install >/dev/null 2>&1
check "re-running does not add a second require line" "1" \
      "$(grep -c 'require("hypr.yazi-bindings")' "$CFG/hypr/hyprland.lua")"

# A user's own style override in theme.toml is not theirs to lose.
printf '[mgr]\ncwd = { fg = "#123456" }\n' > "$CFG/yazi/theme.toml"
run_install >/dev/null 2>&1
check_contains "a hand-written theme.toml is edited, not replaced" 'cwd = { fg = "#123456" }' \
      "$(cat "$CFG/yazi/theme.toml")"
check_contains "and still selects the flavor" 'dark = "omarchy"' "$(cat "$CFG/yazi/theme.toml")"

# A foreign flavor is a decision: install must say so and leave the file alone.
printf '[flavor]\ndark = "catppuccin-mocha"\n' > "$CFG/yazi/theme.toml"
out="$(run_install 2>&1)"
check_contains "a flavor the user chose is reported" "catppuccin-mocha" "$out"
check "and left untouched" 'dark = "catppuccin-mocha"' \
      "$(grep '^dark' "$CFG/yazi/theme.toml")"

# Yazi's absence cannot be simulated without taking /usr/bin away from the script, so what is asserted at
# runtime is the branch that *is* reachable here: when yazi is installed the installer reports its version.
# The missing-package branch is pinned statically instead (test_regression_yazi.py: the message names
# `omarchy pkg add yazi`, and the installer contains no `pacman`, `sudo` or `pkexec` at all).
out="$(run_install 2>&1)"
check_contains "an installed yazi is reported with its version" "yazi 26.9.1" "$out"

# ── uninstall ───────────────────────────────────────────────────────────────────────────────────
printf -- '-- my own hyprland.lua\nhl.monitor({ output = "eDP-1" })\n' > "$CFG/hypr/hyprland.lua"
run_install >/dev/null 2>&1
# A theme.toml that selects our flavor: the uninstall has to say it is still there, because it is not the
# installer's to remove.
printf '[flavor]\ndark = "omarchy"\n' > "$CFG/yazi/theme.toml"
out="$(run_install --uninstall 2>&1)"; code=$?
check "uninstalling succeeds" "0" "$code"
check "the CLI link is gone" "no" "$([[ -e $BIN/omarchy-yazi ]] && echo yes || echo no)"
check "the launcher link is gone" "no" "$([[ -e $BIN/omarchy-launch-yazi ]] && echo yes || echo no)"
check "the bindings fragment is gone" "no" "$([[ -e $CFG/hypr/yazi-bindings.lua ]] && echo yes || echo no)"
check "the require line is gone" "0" \
      "$(grep -c 'require("hypr.yazi-bindings")' "$CFG/hypr/hyprland.lua")"
check_contains "everything else in the config survives" "-- my own hyprland.lua" \
      "$(cat "$CFG/hypr/hyprland.lua")"
check "the generated flavor is gone" "no" \
      "$([[ -d $CFG/yazi/flavors/omarchy.yazi ]] && echo yes || echo no)"
check "our desktop entry is gone" "no" \
      "$([[ -e $DATA/applications/yazi.desktop ]] && echo yes || echo no)"
check "the installed hook is gone" "no" \
      "$([[ -e $CFG/omarchy/hooks/theme-set.d/yazi-theme-set ]] && echo yes || echo no)"
check_contains "it says the mime default is still yazi's" "still opened with yazi.desktop" "$out"
check_contains "and does not pretend the flavor selection is gone" "still selects the flavor" "$out"

# …but a desktop entry that is not ours survives: the uninstall says so instead of deleting another tool's file.
printf '[Desktop Entry]\nExec=yazi %%f\n' > "$DATA/applications/yazi.desktop"
out="$(run_install --uninstall 2>&1)"
check "a foreign desktop entry survives an uninstall" "yes" \
      "$([[ -f $DATA/applications/yazi.desktop ]] && echo yes || echo no)"
check_contains "and the uninstall says why" "is not ours" "$out"

# "Ours" means the marker on the *first* line, which is where this plugin writes it. A file that merely
# mentions the marker further down is somebody else's, and deleting it would be the installer deciding
# ownership from a coincidence.
printf '[Desktop Entry]\n# generated by omarchy-yazi\nExec=yazi %%f\n' > "$DATA/applications/yazi.desktop"
out="$(run_install --uninstall 2>&1)"
check "a marker that is not on the first line does not make a file ours" "yes" \
      "$([[ -f $DATA/applications/yazi.desktop ]] && echo yes || echo no)"
check_contains "and it is reported rather than removed" "is not ours" "$out"
rm -f "$DATA/applications/yazi.desktop"

# A Hyprland config with no require line of ours is not rewritten at all: the removal is conditional on the
# line being there, and a config file is not something to touch for nothing.
printf -- '-- a config without our line\n' > "$CFG/hypr/hyprland.lua"
before="$(sha256sum "$CFG/hypr/hyprland.lua" | cut -d' ' -f1)"
out="$(run_install --uninstall 2>&1)"
check "a config without our line is left byte-identical" "$before" \
      "$(sha256sum "$CFG/hypr/hyprland.lua" | cut -d' ' -f1)"
check_absent "and nothing is claimed about removing a line" "took the require line" "$out"

# A link that is not ours is not the installer's to delete.
ln -sfn /bin/true "$BIN/omarchy-yazi"
out="$(run_install --uninstall 2>&1)"
check "a foreign link is left alone" "/bin/true" "$(readlink "$BIN/omarchy-yazi")"
check_contains "and the refusal is reported" "left alone" "$out"

# A config whose only line is our require line: `grep -v` selects nothing, exits 1, and the uninstall has to
# keep going — the `|| true` on that line is load-bearing, not decoration, or the file would be left with the
# line in it (and `mv` never reached).
printf 'require("hypr.yazi-bindings")\n' > "$CFG/hypr/hyprland.lua"
out="$(run_install --uninstall 2>&1)"; code=$?
check "a config holding nothing but our line is cleaned up too" "0" "$code"
check "and the line is gone from it" "0" "$(grep -c 'yazi-bindings' "$CFG/hypr/hyprland.lua")"

# No theme.toml at all: the uninstall reads it to report the flavor selection, and a missing file must not put
# the desktop's error on the user's screen. (`grep` complaining about a file that is not there is exactly the
# noise this suppresses.)
rm -f "$CFG/yazi/theme.toml"
out="$(run_install --uninstall 2>&1)"; code=$?
check "uninstalling with no theme.toml still succeeds" "0" "$code"
check_absent "and no complaint about a file that does not exist leaks out" "No such file" "$out"
check_absent "and it does not claim a selection it cannot read" "still selects the flavor" "$out"
rm -f "$BIN/omarchy-yazi"

printf 'installer contract: %d passed, %d failed\n' "$pass" "$fail"
(( fail == 0 ))
