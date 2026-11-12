# Changelog

All notable changes to omarchy-yazi are documented here.

## 0.1.0

### Added

- **Yazi as the desktop's file manager.** `inode/directory` is claimed for yazi's own desktop entry
  (`yazi.desktop`), which is the one switch every route goes through: `xdg-open <dir>`, an application's
  "show in folder", and the keybinding all end up in yazi. One mime type and no others — a file manager
  that silently took over PDFs or images would be a surprise, not an integration.
- **The file manager keys point at it.** `SUPER + SHIFT + F` opens yazi in the home directory and
  `SUPER + ALT + SHIFT + F` opens it where the focused terminal stands (Omarchy's own
  `omarchy-cmd-terminal-cwd`, with the home directory as the fallback on a box without that helper). Both
  are `o.rebind`, because both keys already carry Omarchy's binding for its preinstalled Files app, and
  two bindings on one key would be decided by registration order.
- **A launcher that opens the directory it was asked for**: `bin/omarchy-launch-yazi [<path>|--cwd]` runs
  yazi through `xdg-terminal-exec` with the app-id `org.omarchy.yazi` — the same mechanism that runs a
  `Terminal=true` desktop entry, so the keybinding, `xdg-open <dir>` and an application's "show in folder"
  cannot drift apart, and Omarchy's own terminal preference list decides which terminal appears. A path
  argument (what `%f` passes) opens that directory, a *file* argument opens its directory, and a path that
  is not there is reported on stderr rather than silently replaced by the home directory.
- **A desktop entry of its own, installed into `~/.local/share/applications`.** Yazi's package entry says
  `Terminal=true`. Callers that honour that (glib: `gio open`, a GTK file dialog's "show in folder") work;
  `xdg-open` does **not** — it ran bare `yazi` with no terminal attached and yazi exited with
  *Inappropriate ioctl for device*, so nothing opened at all (measured on this machine, see
  `docs/VERIFICATION.md`). This plugin's entry sits earlier in XDG precedence, runs the launcher and sets
  `Terminal=false` — because the launcher is what starts the terminal — so every caller gets a window. Both
  the installer and the uninstall only ever touch an entry carrying this plugin's marker, so a
  `yazi.desktop` you wrote yourself is neither overwritten nor deleted.
- **Themed from the applied theme, live.** `omarchy-yazi theme` reads
  `~/.local/state/omarchy/current/theme/colors.toml` and generates
  `~/.config/yazi/flavors/omarchy.yazi/flavor.toml` — a yazi *flavor*, which yazi merges with the user's
  own `theme.toml` and lets the user's styles win. Nothing is baked in, so any Omarchy theme (including
  one written by hand) produces a correctly coloured yazi.
- **Selecting the flavor without clobbering the user's `theme.toml`.** It is created when absent; an
  existing one is edited additively (the `[flavor]` keys only, every other line byte-for-byte identical);
  a `[flavor]` that already names a different flavor is *reported and left alone* unless `--force` says
  otherwise. An already-selected flavor is not rewritten at all, which is what keeps the theme hook
  idempotent.
- `theme-set` hook: regenerates the flavor on every theme change, without ever overruling a choice and
  without failing the theme change if it cannot run.
- `omarchy-yazi status [--json]` reports the whole chain: the applied theme, whether the flavor is
  current (or stale), what the flavor selection says, which application opens a folder, and whether the
  bindings are wired. It is what `install.sh` prints at the end, so "did it work" is answered by the
  install itself.
- `install.sh` / `install.sh --uninstall`, needing **no root**: the CLI and the launcher are symlinked
  into a user bin directory, the mime default is per-user, the bindings fragment is copied into the
  Hyprland config and required from `hyprland.lua`, and the hook is installed through
  `omarchy hook install`. Uninstall removes exactly those, refuses to remove a link that is not its own,
  and says plainly what it cannot put back (the mime default, and the flavor line in the user's
  `theme.toml`).

### Notes

- The package is not installed by this plugin: when `yazi` is missing the installer *says the command*
  (`omarchy pkg add yazi`) rather than reaching for root on the user's behalf.
- Yazi's config files other than the flavor and the `[flavor]` selection are never touched — not
  `yazi.toml`, not `keymap.toml`. That is a test, not a promise: the CLI is scanned for ever naming them.
- **Mutation-measured, four targets, all at 1.00** (`bin/omarchy-yazi`, `bin/omarchy-launch-yazi`,
  `hooks/yazi-theme-set`, `install.sh`), against a floor of 0.80. One mutant is recorded as unobservable
  rather than killed — the `|| true` that takes the require line back out of the user's `hyprland.lua` —
  with the measurement and the POSIX reason in `tests/mutation.json`; the `|| true` itself is pinned by a
  test, since without it the uninstall would abort before the rewrite on a config holding nothing else.
  Two things the engine cannot see are documented instead of excused: `bin/bindings.lua` (no Lua engine;
  pinned by the regression and installer tests) and the pieces of both suites that live outside the unit
  file each target commands.
