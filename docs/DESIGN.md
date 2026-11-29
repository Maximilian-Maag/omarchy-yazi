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
* The entry passes `--detach`, because a caller that runs it in the foreground waits for it and the
  launcher `exec`s `uwsm-app`, which stays for the window's lifetime. `xdg-open`'s generic path is such a
  caller — it runs the entry's `Exec` with `env "$command" "$@"` and waits, assuming a file manager that
  daemonises the way Nautilus does — so `timeout 10 xdg-open <dir>` returned 124 while the window was open
  (measured, `docs/VERIFICATION.md`). `--detach` re-invokes the launcher in a session of its own and
  returns, which keeps one launch line *and* gives the caller its exit status at once. The keybinding does
  not need it: the compositor does not wait for what it spawns.

The one thing this plugin deliberately does **not** do is remove the preinstalled Files app. Nautilus is
still a dependency of other parts of Omarchy (`nautilus-python` extensions, the theme's background
handling), and "which application opens a folder" is a per-user setting — removing a package is a decision
for the user, not for an installer. `status` names whichever application currently answers, so the state is
never a guess.

## Asking the bus instead of the mime default

Two different questions reach a file manager, and the mime type only answers one of them:

- *Open this folder* — `xdg-open <dir>`, a desktop entry, a portal's `OpenDirectory` … resolved through
  `inode/directory`, which is link 1 above.
- *Show this file* — a browser's "Show in folder", a download manager's reveal, an IDE's "reveal in file
  manager". These do **not** use the mime type. They call `org.freedesktop.FileManager1.ShowItems(uris,
  startup_id)` on the session bus and expect whoever owns that name to answer. On Omarchy the owner is
  Nautilus, whose activation file ships in `/usr/share/dbus-1/services`.

So a fourth piece: `bin/omarchy-yazi-filemanager1`, a service that owns the name and answers those three
methods, plus **two** ways of getting it started:

- `~/.config/systemd/user/omarchy-yazi-filemanager1.service` — a user unit, enabled at install, so the name
  is owned from the session start. This is the one that answers in practice, and the reason is a property of
  this desktop's bus: it is **dbus-broker**, which builds its activation units when it *starts*. A
  `.service` file that appears afterwards is read — the bus even logs the `/usr/share` one as the duplicate
  it ignores, so ours wins the name — but no unit is created for it, so a request that needs activating just
  waits. Measured on this machine: with only the activation file, `gdbus call … ShowItems` hung until its own
  timeout, nothing was started and nothing was logged; with the unit enabled the same call opened the folder
  immediately.
- `~/.local/share/dbus-1/services/org.freedesktop.FileManager1.service` — the activation file, kept because
  it costs nothing, makes the name *activatable* on a bus that does honour a new file (and is what the
  integration test exercises on a private `dbus-run-session`), and is the mechanism on a plain
  dbus-daemon machine.

Because of that, the unit asks for `--idle-timeout 0`: a service that exits would leave the name free with
no unit for the bus to start, and "show in folder" would hang until something restarted it. The idle timeout
still applies to a hand-run service, where activation is dynamic. `status` reports both the unit's state and
who holds the name, so the failure mode above is a line of output rather than a mystery.

A caveat worth stating: if something else already owns the name when the session starts (a running Nautilus
holding `org.freedesktop.FileManager1`), that thing answers and our service exits saying so. `status` names
it, and dropping the preinstalled Files app is what hands the name over — the user's decision, not an
installer's.

Its other design choices follow the rest of the plugin:

- **The decisions are plain functions**, `directory_for`, `directories` and `handle`, and the D-Bus object is
  a three-method shim over them. That is what lets the interesting cases — a file means its directory, a
  URI that cannot be read is dropped rather than pointed at `$HOME`, a multi-selection is one window, a
  startup id travels to the window — be tested without a bus. The bus parts are tested with one
  (`tests/test_integration_filemanager1.py` runs a private `dbus-run-session`, so activation, dispatch,
  reply and the service's own shutdown are all real).
- **It ends in the same launcher.** `omarchy-launch-yazi <dir>`, exactly what the keybinding and the desktop
  entry call, so the four routes cannot drift apart.
- **`ShowItemProperties` opens the containing directory** rather than inventing a properties dialog. Yazi
  has none; refusing would make the calling application show an error where the user asked for a folder.
- **Losing is a designed outcome.** The name is taken with do-not-queue: if something else already answers
  for the file manager, the service exits and says so, because queueing would mean holding requests it
  never receives. `status` reports who holds the name, so "why did that open in Files again?" has an
  answer: whatever already owned the name at the time.

Two traps found the hard way, both worth keeping:

- **A `dbus.service.BusName` that is not kept is released.** The first version called it and dropped the
  return value; the name printed as taken and the service looked healthy, but the object was collected
  immediately, the name went back to the bus, and the next request activated *Nautilus* instead. The fix is
  one reference held for the lifetime of the loop, with a comment saying why.
- **The interpreter is pinned, and this is the only file here where that is true.** The bus starts this
  process, so there is no shell in between to inherit a `python3` from; the code needs `dbus-python` and
  PyGObject, which are installed for the system Python (they are what Nautilus' own Python extensions run
  on). A version manager's `python3` earlier in PATH has neither, so the shebang names `/usr/bin/python3`,
  the installer checks that it can import both and otherwise says `omarchy pkg add python-dbus
  python-gobject`, and the service says the same when it cannot import them. Its bus libraries are also
  imported *inside* `serve()`, so the rest of the file — the part with the decisions — stays testable under
  any interpreter.

## Answering the dialog instead of the toolkit

The fifth route looks like the others and is not. "Show in folder" is a bus call and "open this folder" is a
mime type; "Open…" is neither. A toolkit that offers a file dialog asks
`org.freedesktop.impl.portal.FileChooser` over the session bus, and the *portal backend* named for that
interface is what draws the answer. Nothing about the application is consulted, so there is no per-application
configuration to keep up to date and no toolkit to patch — one preference, one interface.

`xdg-desktop-portal-termfilechooser` is such a backend, and its dialog is a terminal file manager program it
launches with `--chooser-file`. That is the whole reason this route is short: the plugin owns the backend's
config (which names yazi, and the wrapper the backend ships), the preference that selects it, and its unit.
It owns no dialog code at all.

Four decisions it would be easy to get wrong:

- **The preference file is `hyprland-portals.conf`, not `portals.conf`.** The portal's own documentation names
  `$XDG_CONFIG_HOME/xdg-desktop-portal/portals.conf`, and this plugin's first version wrote exactly that. It
  is not read on 1.22: the *desktop-suffixed* name is searched in `$XDG_CONFIG_HOME`, and the generic name only
  from `/etc/xdg`, `~/.local/share` and `/usr/share`. Measured with `G_MESSAGES_DEBUG=all` —
  `Looking for portals configuration in '/home/…/.config/xdg-desktop-portal/hyprland-portals.conf'` — and
  then `Using termfilechooser.portal for org.freedesktop.impl.portal.FileChooser (interface specific config)`.
  Writing the documented name alone is a silent no-op, which is the worst kind. Details in
  `docs/VERIFICATION.md`.
- **The key goes inside `[preferred]`, and the file is the user's.** `portals.conf` is a real config file that
  a desktop may already have (`default=gtk` here), so the installer rewrites it line by line — inserting the
  key at the end of the section, before the next header — instead of appending at EOF, where the key would
  belong to whatever section came last and do nothing. The uninstall removes exactly that line, and takes the
  file with it only when nothing else is left in it.
- **`GTK_USE_PORTAL=1` has to be set for GTK 3.** GTK 4 asks the portal; GTK 3 applications (Thunderbird,
  and most of the older desktop) draw their own dialog and never reach a backend. It lives in the bindings
  fragment rather than in `hyprland.lua` because the fragment is the file the installer already owns and
  already removes — so the uninstall takes the variable away with it, instead of leaving a session-wide
  setting pointing at a route that is gone.
- **The chooser is given an app-id of its own.** The backend starts `TERMCMD`, so the plugin sets
  `TERMCMD=xdg-terminal-exec --app-id=yazi-chooser`, and the fragment carries one window rule matching
  `class ^yazi-chooser$` with Omarchy's `floating-window` tag. A dialog that opens tiled in the current
  workspace is a dialog that pushes the application out of the way; a rule matching `foot` would also float
  the yazi opened by keybinding, which is not a dialog and is tiled on purpose.

The backend itself is a package, so the same rule as yazi applies: the installer names
`omarchy pkg aur add xdg-desktop-portal-termfilechooser` and finishes everything else. It also looks in
`~/.local/libexec` first, because the backend is a small C program and nothing about this route needs root —
the machine this was developed on runs a build of its own. What it never does is write the preference with no
backend behind it: a `portals.conf` naming a backend that is not installed takes the dialog away from every
application rather than giving it to yazi.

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
