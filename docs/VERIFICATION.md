# Verification

What was checked, how, and what only a person at the machine can check. Written down because "it worked
when I ran it" is not a claim anyone can repeat.

## The suites

`tools/run_tests.sh` runs six kinds, in escalating cost order, plus policy as code:

| kind | what it covers | file |
|---|---|---|
| policy | the repository's own rules: the five test kinds exist, the mutation floor, no root in the installer, version strings in step | `policy.json` + `tools/policy_check.py` |
| unit | the palette → flavor mapping (a pure function), and every branch of selecting the flavor in the user's `theme.toml` | `tests/test_unit_yazi.py` |
| regression | what must never happen: writing `yazi.toml`/`keymap.toml`, replacing a flavor the user chose, the hook passing `--force`, the installer reaching for root, the launcher hardcoding a terminal | `tests/test_regression_yazi.py` |
| integration | the real CLI over a throwaway XDG tree: generate, regenerate, refuse, force, status — with `xdg-mime` and `yazi` stubbed at `subprocess.run` | `tests/test_integration_yazi.py` |
| shell | the installer's contract and the hook's, in a throwaway HOME with a stubbed desktop: links, mime claim, fragment, require line, hook, flavor, and uninstall removing only its own files | `tests/shell/test_install.sh`, `tests/shell/test_theme_set.sh` |
| e2e | the launcher's argv (both modes, and the fallback on a box with no Omarchy helpers), then the *installed* symlink on PATH, then yazi's desktop entry | `tests/e2e/test_yazi.sh` |
| mutation | four targets (`bin/omarchy-yazi`, `bin/omarchy-launch-yazi`, `hooks/yazi-theme-set`, `install.sh`); `bin/bindings.lua` is exempt with a reason, and what it must do is pinned by the regression suite | `tests/mutation.json` |

## The measured facts this plugin rests on

Each of these was read off the machine rather than assumed, and each one decides something in the code:

- **yazi 26.9.1** ships `/usr/share/applications/yazi.desktop` with `Terminal=true`, `Exec=yazi %f` and
  `MimeType=inode/directory`. `Terminal=true` means *the desktop* starts a terminal, and on Omarchy that
  is `xdg-terminal-exec` (present: `/usr/bin/xdg-terminal-exec`, preferring `foot` from
  `/usr/share/omarchy/default/xdg-terminal-exec/hyprland-xdg-terminals.list`). So the launcher uses the
  same command, with the app-id `org.omarchy.yazi`.
- **Yazi's flavor layout** (docs for 26.9.1): `~/.config/yazi/flavors/<name>.yazi/flavor.toml`, merged by
  yazi with the user's `theme.toml`, the user's file winning. The generated flavor is checked against the
  *shipped* preset's key names and style syntax (`yazi-config/preset/theme-dark.toml` at tag `v26.9.1`),
  and every generated file is parsed with `tomllib` in the unit tests — a flavor that is not valid TOML is
  a yazi that refuses to start.
- **Omarchy's bindings**: `o.bind("SUPER + SHIFT + F", "File manager", { omarchy = "nautilus" })` and the
  `-cwd` variant for `SUPER + ALT + SHIFT + F`, where `{ omarchy = "x" }` becomes `omarchy-launch-x` on
  PATH (`helpers.lua`) and `o.rebind` removes an existing binding first (`helpers.lua:154`). Hence the two
  `o.rebind` calls and the launcher that has to be on PATH by name.
- **The applied theme** is recorded in two places on Omarchy, and they are not equivalent:
  `~/.local/state/omarchy/current/theme` and `~/.local/state/omarchy/current/theme.name`. On this machine
  `current/theme` is a real *directory* (the theme is a git clone that was applied in place, with
  `colors.toml` symlinked into the checkout) and only `theme.name` names it — reading the name off a
  symlink therefore reported "no name" while the palette was being read correctly all along, which is what
  `omarchy theme current` (`Yellow On Black`) disagreed with. `status` now takes the name from `theme.name`
  and keeps the symlink as the fallback. The palette keys read here are the ones the applied theme actually
  defines (`accent`, `selection`, `muted`, `background`, `foreground`, `red`, `green`, `yellow`, `orange`,
  `bright_foreground`), each with a documented fallback chain.
- **Nautilus stays installed.** Removing a package is the user's decision, not an installer's, and other
  parts of Omarchy still reference it. `status` prints whichever application currently answers for
  `inode/directory`, so the state is never guessed.

## The live install, on this machine

- `yazi 26.9.1` installed from `extra` (`pkexec pacman -S --needed yazi`, i.e. with the user's own
  authorization — the plugin's installer never does this).
- `./install.sh` run as the user: CLI and launcher symlinked into `~/.local/bin`, `inode/directory` set to
  `yazi.desktop`, the bindings fragment copied into `~/.config/hypr/` and required from `hyprland.lua`,
  the flavor generated from the applied theme, `hyprctl reload` run, and `omarchy-yazi status` printed at
  the end as the install's own report.
- `omarchy-yazi status` after it: which theme is applied, whether the flavor is current, what opens a
  folder, whether both bindings are wired.

## What needs a person at the machine

One thing a script cannot honestly claim, plus one it can only half-check.

1. **A real folder opening in yazi — measured here, for both routes.** `gio open ~/Downloads` opened a
   window titled *Yazi: Downloads*. `xdg-open ~/Downloads` opened the same window through this plugin's
   entry, and the running `yazi` process's `/proc/<pid>/cwd` was the directory `~/Downloads` points at
   (it is a symlink into the user's Nextcloud folder here) — i.e. the directory asked for, resolved, which
   is the strongest evidence available without a person watching. Before the entry and the launcher's path
   argument existed, that same command produced no window at all and
   `Error: Inappropriate ioctl for device (os error 25)`.
2. **The keys reaching the launcher.** `SUPER + SHIFT + F` and `SUPER + ALT + SHIFT + F` after the
   `hyprctl reload` the installer ran: yazi must appear in the home directory and in the active terminal's
   directory respectively. A binding only exists once the config has been loaded, and only a keypress
   exercises Hyprland's dispatcher end to end — the launcher's argv is pinned by the e2e suite, the
   dispatcher's behaviour is not something a script here can press.

Where a check could not be made, this file says so rather than implying otherwise. In particular the e2e
suite asserts yazi's desktop entry *when the package is installed* and prints a note when it is not
(CI has no yazi), and the installer's missing-package branch is pinned statically (the message names
`omarchy pkg add yazi`, and the installer contains no `pacman`/`sudo`/`pkexec` at all) because simulating
"yazi is absent" would mean taking `/usr/bin` away from the script under test.
