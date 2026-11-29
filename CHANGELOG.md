# Changelog

All notable changes to omarchy-yazi are documented here.

## 0.2.0

### Added

- **An application's "Open…" opens yazi.** A file dialog is not a file manager: a GTK or Qt application asks
  `xdg-desktop-portal` for `org.freedesktop.impl.portal.FileChooser`, and a portal *backend* draws the
  answer. `install.sh` now points that one interface at
  [`xdg-desktop-portal-termfilechooser`](https://github.com/hunkyburrito/xdg-desktop-portal-termfilechooser)
  — a backend whose dialog is a terminal file manager — so "Open…" and "Save…" land in yazi while every
  other portal interface keeps the backend it had. The backend is a package, so the installer names the
  command (`omarchy pkg aur add xdg-desktop-portal-termfilechooser`) instead of installing it, and a build of
  the user's own in `~/.local/libexec` is used when it is there.
- **GTK 3 applications are told to ask the portal.** `GTK_USE_PORTAL=1` lives in the bindings fragment, the
  one Hyprland file this plugin owns; without it GTK 3 apps (Thunderbird, and most of the older desktop)
  draw their own dialog and never reach a backend at all. GTK 4 asks either way.
- **The chooser floats, the file manager does not.** The backend's terminal is started with
  `--app-id=yazi-chooser`, so one window rule catches exactly the dialog and gives it Omarchy's
  `floating-window` treatment; yazi opened by keybinding stays tiled.
- `status` reports the file-dialog route as five separate facts — backend, portal definition, the preference
  naming it, the backend's unit, and `GTK_USE_PORTAL` — because each one has a different fix, and
  `omarchy-yazi status --json` carries them as `file_dialog`.

### Note

- The preference goes into `~/.config/xdg-desktop-portal/hyprland-portals.conf`, not `portals.conf`: on
  xdg-desktop-portal 1.22 the *desktop-suffixed* name is what is read from `$XDG_CONFIG_HOME`, and the
  generic name is only searched from `/etc/xdg`, `~/.local/share` and `/usr/share`. Writing the documented
  name alone silently does nothing — measured with `G_MESSAGES_DEBUG=all`, see `docs/VERIFICATION.md`.

## 0.1.2

### Fixed

- **`xdg-open <dir>` returns instead of waiting for the window.** The desktop entry ran the launcher in the
  foreground, and the launcher `exec`s `uwsm-app`, which stays for the app's lifetime — so a caller that
  waits for the command it ran waited for yazi to be closed. `xdg-open`'s generic path is exactly that: it
  runs an entry's `Exec` with `env "$command" "$@"` and waits, because it assumes a file manager that
  daemonises the way Nautilus does. Measured here with the installed entry: `timeout 10 xdg-open
  ~/Dokumente` returned 124 while the window was open. The entry now passes `--detach`, which hands over to
  a copy of the launcher in a session of its own and returns at once. The keybinding needed nothing (the
  compositor does not wait), and `gio open` and the bus service were already non-blocking.

## 0.1.1

### Fixed

- **A `[flavor]` header with a trailing comment is recognised.** `[flavor] # my choice` read as "no
  `[flavor]` section", so `theme` appended a second `[flavor]` table — invalid TOML, which yazi refuses to
  start on — and skipped the foreign-flavor refusal. `status` also read the selection from anywhere in the
  file rather than from the section yazi actually honours, so it could disagree with the action the same
  file implies.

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
- **A service for applications that ask the *bus* for a file manager.** `inode/directory` covers "open this
  folder", but an application asking to *show* a file — a browser's "Show in folder", a download manager's
  reveal, the xdg-desktop-portal's `OpenDirectory` — does not use the mime type: it calls
  `org.freedesktop.FileManager1.ShowItems` on the session bus, which Nautilus answers. This plugin installs a
  service behind that name (`bin/omarchy-yazi-filemanager1`), a systemd user unit that owns the name from the
  session start, and an activation file in `~/.local/share/dbus-1/services` for a bus that can start a newly
  installed one. `status` reports who holds the name right now. (Both, and why, is in `docs/DESIGN.md`: this
  desktop's bus is dbus-broker, which cannot start a service file it did not see at its own startup.)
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
- **Mutation-measured, five targets, all at 1.00** (`bin/omarchy-yazi`, `bin/omarchy-yazi-filemanager1`,
  `bin/omarchy-launch-yazi`, `hooks/yazi-theme-set`, `install.sh`), against a floor of 0.80. One mutant is
  recorded as unobservable rather than killed — the `|| true` that takes the require line back out of the
  user's `hyprland.lua` — with the measurement and the POSIX reason in `tests/mutation.json`; the `|| true`
  itself is pinned by a test, since without it the uninstall would abort before the rewrite on a config
  holding nothing else. Two things the engine cannot see are documented instead of excused:
  `bin/bindings.lua` (no Lua engine; pinned by the regression and installer tests) and the pieces of both
  suites that live outside the unit file each target commands.
- **The service needs `dbus-python` and PyGObject for `/usr/bin/python3`** — which is what Nautilus' own
  Python extensions already run on, so on an Omarchy box they are present. It is the one file here with a
  pinned interpreter, because the bus starts it: there is no shell to inherit a `python3` choice from, and
  this machine's `python3` is a version manager's Python without either library. When they are missing the
  installer says `omarchy pkg add python-dbus python-gobject` instead of letting a request fail silently,
  and the service says the same when it cannot import them.
