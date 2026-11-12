# Design

Why this plugin is shaped the way it is. The mechanics are in the README; this is the reasoning, and the
things that would look like over-engineering without it.

## What "the default file manager" actually means on Omarchy

There is no single setting called "file manager". A folder reaches an application through a chain, and the
chain has three links that matter:

1. **The mime type.** `inode/directory` is what `xdg-open <dir>`, a portal, and an application's "show in
   folder" all resolve through. Yazi's package ships `yazi.desktop` with `Terminal=true`,
   `Exec=yazi %f` and `MimeType=inode/directory` — so claiming that one type for that one entry is the
   whole switch, and it needs no repackaging, no wrapper script and no root.
2. **The keybinding.** Omarchy binds `SUPER + SHIFT + F` and `SUPER + ALT + SHIFT + F` to
   `omarchy-launch-nautilus{,-cwd}`. Both are `o.rebind` calls here, because they are already bound:
   `o.bind` would leave two bindings on one key and let registration order decide which opens.
3. **The terminal.** A `Terminal=true` entry does not start a terminal by itself — the desktop does, and on
   Omarchy that is `xdg-terminal-exec` with `/usr/share/omarchy/default/xdg-terminal-exec/` deciding which
   emulator (`foot` here). The launcher therefore uses `xdg-terminal-exec` too, with the app-id
   `org.omarchy.yazi`. A hand-rolled `foot -e yazi` would have been a second, *different* answer to a
   question the desktop already answers — and the keybinding and a double-clicked folder would drift apart
   the first time someone changed their terminal.

**Which link turned out to be the weak one, and why it needed a fourth piece.** Link 1 alone is not enough,
because "the desktop starts a terminal for `Terminal=true`" is an assumption about the *caller*: glib does
it (`gio open`, and so every GTK "show in folder"), and `xdg-open` does not — measured here, it ran bare
`yazi` with no terminal attached, yazi exited with *Inappropriate ioctl for device*, and the user saw
nothing happen at all. So the plugin installs its own entry into `~/.local/share/applications`, which the
desktop searches *before* `/usr/share/applications`: same name, same mime type, but `Exec=omarchy-launch-yazi
%f` and `Terminal=false`, because the launcher is what starts the terminal. Every caller now lands in link 3,
and the entry and the keybinding run the same command. Two consequences worth stating:

* `%f` means the launcher has to *use* its argument. The first version ignored it and always opened the home
  directory — which looks like it works, and is wrong for exactly the case the entry exists for
  (`xdg-open ~/Downloads`). A file argument opens its directory ("show in folder"), and a path that is not
  there is reported on stderr instead of being silently swapped for `$HOME`.
* Both the installer and the uninstall only touch an entry whose first line is this plugin's marker, so a
  `yazi.desktop` written by the user is neither overwritten nor deleted — the same rule as `theme.toml`.

The one thing this plugin deliberately does **not** do is remove the preinstalled Files app. Nautilus is
still a dependency of other parts of Omarchy (`nautilus-python` extensions, the theme's background
handling), and "which application opens a folder" is a per-user setting — removing a package is a decision
for the user, not for an installer. `status` names whichever application currently answers, so the state is
never a guess.

## A flavor, not a `theme.toml`

Yazi separates two things: a **flavor** (`flavors/<name>.yazi/flavor.toml`) is a ready-made theme, and the
user's **`theme.toml`** selects one and overrides individual styles on top. Yazi merges them, and the
user's file always wins.

That split is why this plugin generates a flavor rather than writing a theme file:

- a theme change rewrites only a file this plugin owns and marks as its own, so it cannot destroy a style
  the user set by hand;
- selecting the flavor is one `[flavor]` key, which is small enough to add to a file the plugin does not
  own *without* rewriting it (see below);
- the user can keep overriding any single style, and yazi's merge keeps doing what it promises.

The generated flavor sets colours and the border glyph and nothing else — no icons, no previewers, no key
bindings. Yazi's defaults for those are good, and a file manager plugin that changed how previews work
would be doing something nobody asked for.

### The fallback routes

An Omarchy theme is not required to define every semantic colour. Each one this plugin reads falls back
along a documented route (`selection → lighter_background → background`, `red → bright_red → accent`, …)
rather than emitting an empty value. That matters more than it looks: yazi reads an empty colour as
*"inherit from the terminal"*, so an empty value makes yazi **less** themed than not setting the key at
all. The unit tests assert that no style in a generated flavor carries an empty `fg`/`bg`, for a full
theme, a minimal one, and an empty palette.

## The one file that belongs to the user

`~/.config/yazi/theme.toml` is edited, never replaced. Five outcomes, and each exists for a case that
really happens:

| outcome | when | what is written |
|---|---|---|
| `created` | no file at all | the `[flavor]` section, nothing else — every other setting stays yazi's to choose |
| `selected` | file exists, no `[flavor]` section | the section is appended; every existing line is preserved byte-for-byte |
| `updated` | section exists but names nothing (or `""`) | those keys are replaced |
| `already` | section already names our flavor | **nothing** — the text is returned untouched |
| `foreign:<name>` | section names a different flavor | **nothing**; the caller reports it and exits `4` |

`already` is what makes the theme hook idempotent: the hook runs on every theme change, and a variant that
rewrote the file each time would touch its mtime on every set. `foreign:` is the deliberate cost of
respecting a decision — a user who picked `catppuccin-mocha` does not want their choice silently replaced
by a plugin they installed for a *different* reason. `--force` is the way past it, spelled out on the
command that writes, so no hook or script can set it by accident (the regression tests assert the hook
never passes it).

## Why the CLI is a script with no `.py` suffix

`bin/omarchy-yazi` lands on PATH and is called by name from three places (the installer, the hook, and the
user). A `.py` name would work, but the thing users run is a command, and `omarchy-*` is the naming Omarchy
itself uses. The tests load it by path (`tests/cli.py`), which also means an accidental top-level
side effect would be caught by every test rather than by a user.

## What is verified, and what needs hands

See `docs/VERIFICATION.md`. Nothing in this plugin needs root, so the install path is verified end to end
in the shell and e2e suites; the parts a machine cannot answer for itself — that a *real* `xdg-open` in a
*real* session opens yazi, and that the keybinding reaches the launcher after a real config reload — are
listed there as the checks that were made by hand.
