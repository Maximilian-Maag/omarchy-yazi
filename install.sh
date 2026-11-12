#!/bin/bash
# omarchy-yazi install script. Run once after cloning, or re-run to update:
#
#   ./install.sh                     install / update everything
#   ./install.sh --uninstall         remove what this script installed, and only that
#   OMARCHY_YAZI_BIN=~/.local/bin ./install.sh   where the CLI and the launcher are symlinked
#
# Nothing here needs root. The CLI and its launcher go into a *user* bin directory (`~/.local/bin`,
# which is on PATH), yazi itself is a package — so when it is missing this script names the command that
# installs it instead of reaching for sudo behind the user's back — and the mime default is a per-user
# `xdg-mime` setting. Removing yazi, or a desktop that opens folders differently, is then something the
# user decides, not something an installer did to them.
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${OMARCHY_YAZI_BIN:-$HOME/.local/bin}"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}"
HYPR_DIR="$CONFIG_DIR/hypr"
HYPR_MAIN="$HYPR_DIR/hyprland.lua"
FRAGMENT="$HYPR_DIR/yazi-bindings.lua"
REQUIRE_LINE='require("hypr.yazi-bindings")'
CLI="$BIN_DIR/omarchy-yazi"
LAUNCHER="$BIN_DIR/omarchy-launch-yazi"
BIN_SRC="$PLUGIN_DIR/bin/omarchy-yazi"
LAUNCHER_SRC="$PLUGIN_DIR/bin/omarchy-launch-yazi"
MIME="inode/directory"
ENTRY="yazi.desktop"

say() { printf '  %s\n' "$1"; }
warn() { printf 'WARNING: %s\n' "$1" >&2; }

link() {  # link <source> <destination>
  local source="$1" dest="$2"
  chmod +x "$source"
  mkdir -p "$(dirname "$dest")"
  if [[ -L $dest ]] && [[ "$(readlink -f "$dest")" == "$(readlink -f "$source")" ]]; then
    say "$(basename "$dest") already linked to this checkout."
  else
    ln -sf "$source" "$dest"
    say "linked $(basename "$dest") -> $source"
  fi
}

unlink_ours() {  # unlink_ours <path> <source it must point at>
  local dest="$1" source="$2"
  if [[ -L $dest ]] && [[ "$(readlink -f "$dest")" == "$(readlink -f "$source")" ]]; then
    rm -f "$dest"
    say "removed $dest"
  elif [[ -e $dest ]]; then
    warn "$dest is not a link into this checkout — left alone."
  fi
}

uninstall() {
  echo "omarchy-yazi: uninstalling"
  unlink_ours "$CLI" "$BIN_SRC"
  unlink_ours "$LAUNCHER" "$LAUNCHER_SRC"

  if [[ -f $FRAGMENT ]]; then
    rm -f "$FRAGMENT"
    say "removed $FRAGMENT"
  fi
  if [[ -f $HYPR_MAIN ]] && grep -qF "$REQUIRE_LINE" "$HYPR_MAIN"; then
    # The line is removed by exact content, with `grep` rather than `sed -i`: the user's config is only
    # ever rewritten one line smaller, and no editor is asked to interpret anything in it.
    kept="$(mktemp)"
    grep -vxF "$REQUIRE_LINE" "$HYPR_MAIN" > "$kept" || true
    mv "$kept" "$HYPR_MAIN"
    say "took the require line back out of $HYPR_MAIN"
  fi

  if command -v omarchy >/dev/null 2>&1 && [[ -f $CONFIG_DIR/omarchy/hooks/theme-set.d/yazi-theme-set ]]; then
    rm -f "$CONFIG_DIR/omarchy/hooks/theme-set.d/yazi-theme-set"
    say "removed the theme-set hook"
  fi

  flavor_dir="$CONFIG_DIR/yazi/flavors/omarchy.yazi"
  if [[ -d $flavor_dir ]]; then
    rm -rf "$flavor_dir"
    say "removed $flavor_dir"
  fi

  handler="$(xdg-mime query default "$MIME" 2>/dev/null || true)"
  if [[ $handler == "$ENTRY" ]]; then
    warn "a folder is still opened with $ENTRY: change it with"
    warn "  xdg-mime default <other-entry>.desktop $MIME   (Omarchy's preinstalled Files app is org.gnome.Nautilus.desktop)"
  fi
  if grep -qF '"omarchy"' "$CONFIG_DIR/yazi/theme.toml" 2>/dev/null; then
    say "~/.config/yazi/theme.toml still selects the flavor \"omarchy\" — leave the line, or delete it;"
    say "yazi falls back to its defaults on its own."
  fi
  echo ""
  echo "Done. Reload Hyprland config for the keybindings:  hyprctl reload"
}

if [[ ${1:-} == --uninstall ]]; then
  uninstall
  exit 0
fi

echo "omarchy-yazi: installing from $PLUGIN_DIR"

# ── 1. Validate the plugin ────────────────────────────────────────────────────────────────────
if command -v omarchy >/dev/null 2>&1; then
  omarchy plugin validate "$PLUGIN_DIR" && say "manifest OK."
fi

# ── 2. The CLI and the launcher, on PATH ──────────────────────────────────────────────────────
# Symlinks, not copies: `git pull` then updates the running plugin, and `--uninstall` can tell our links
# from a file somebody else put there.
link "$BIN_SRC" "$CLI"
link "$LAUNCHER_SRC" "$LAUNCHER"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$BIN_DIR is not on PATH — add it, or the bindings will not find omarchy-launch-yazi." ;;
esac

# ── 3. yazi itself ────────────────────────────────────────────────────────────────────────────
# The plugin cannot install a package without root, and asking for root to satisfy a *file manager* is
# the user's call. So: say what is missing, say the command, and carry on with the parts that work.
if command -v yazi >/dev/null 2>&1; then
  say "yazi $(yazi --version 2>/dev/null | awk '/Version:/ {print $2}') is installed."
else
  warn "yazi is not installed — run:  omarchy pkg add yazi"
fi

# ── 4. Make yazi the thing that opens a folder ────────────────────────────────────────────────
if [[ -f /usr/share/applications/$ENTRY ]]; then
  current="$(xdg-mime query default "$MIME" 2>/dev/null || true)"
  if [[ $current == "$ENTRY" ]]; then
    say "$MIME is already opened with $ENTRY."
  else
    xdg-mime default "$ENTRY" "$MIME"
    say "$MIME -> $ENTRY (was ${current:-unset})"
  fi
else
  warn "/usr/share/applications/$ENTRY is missing — install yazi first (omarchy pkg add yazi)"
fi

# ── 5. The keybindings ────────────────────────────────────────────────────────────────────────
if [[ -f $HYPR_MAIN ]]; then
  cp "$PLUGIN_DIR/bin/bindings.lua" "$FRAGMENT"
  if grep -qF "$REQUIRE_LINE" "$HYPR_MAIN"; then
    say "keybindings already wired (fragment updated)."
  else
    printf '\n-- omarchy-yazi keybindings\n%s\n' "$REQUIRE_LINE" >> "$HYPR_MAIN"
    say "wired SUPER + SHIFT + F and SUPER + ALT + SHIFT + F in $HYPR_MAIN"
  fi
else
  warn "$HYPR_MAIN not found — add by hand: $REQUIRE_LINE"
fi

# ── 6. The theme-set hook ─────────────────────────────────────────────────────────────────────
chmod +x "$PLUGIN_DIR/hooks/yazi-theme-set"
if command -v omarchy >/dev/null 2>&1; then
  omarchy hook install theme-set "$PLUGIN_DIR/hooks/yazi-theme-set"
  say "installed the theme-set hook (as yazi-theme-set)."
fi

# ── 7. Theme yazi now ─────────────────────────────────────────────────────────────────────────
"$BIN_SRC" theme || warn "could not generate the flavor yet — run 'omarchy-yazi theme'"

# ── 8. Reload Hyprland ────────────────────────────────────────────────────────────────────────
# A binding exists only once the config is loaded, so an install that skipped this would leave the user
# pressing a key that does nothing until their next login. Re-running the config is what Omarchy's own
# installer does for the same reason.
if command -v hyprctl >/dev/null 2>&1; then
  hyprctl reload >/dev/null 2>&1 && say "reloaded the Hyprland config." \
    || warn "hyprctl reload failed — run it yourself for the keybinding to take effect."
fi

# ── 9. Verify, and say what could not be verified ─────────────────────────────────────────────
echo ""
"$BIN_SRC" status || warn "status failed — the install is incomplete."
echo ""
echo "Try:    SUPER + SHIFT + F            (yazi in the home directory)"
echo "        SUPER + ALT + SHIFT + F      (yazi in the active terminal's directory)"
echo "        xdg-open ~/Downloads         (an application asking for a folder)"
