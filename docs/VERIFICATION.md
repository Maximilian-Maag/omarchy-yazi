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
| integration | the real CLI over a throwaway XDG tree: generate, regenerate, refuse, force, status — with `xdg-mime` and `yazi` stubbed at `subprocess.run`; and the file-manager service on a private `dbus-run-session`, where the bus activates it, a `gdbus call` reaches `ShowItems`, the launcher it asks is the one on PATH, and the service stops on its own | `tests/test_integration_yazi.py`, `tests/test_integration_filemanager1.py` |
| shell | the installer's contract and the hook's, in a throwaway HOME with a stubbed desktop: links, mime claim, fragment, require line, hook, flavor, and uninstall removing only its own files | `tests/shell/test_install.sh`, `tests/shell/test_theme_set.sh` |
| e2e | the launcher's argv (both modes, and the fallback on a box with no Omarchy helpers), then the *installed* symlink on PATH, then yazi's desktop entry | `tests/e2e/test_yazi.sh` |
| mutation | five targets (`bin/omarchy-yazi`, `bin/omarchy-yazi-filemanager1`, `bin/omarchy-launch-yazi`, `hooks/yazi-theme-set`, `install.sh`); `bin/bindings.lua` is exempt with a reason, and what it must do is pinned by the regression suite. The service's target runs both its suites, because the main loop and the do-not-queue flag only exist on a real bus | `tests/mutation.json` |

## The measured facts this plugin rests on

Each of these was read off the machine rather than assumed, and each one decides something in the code:

- **yazi 26.9.1** ships `/usr/share/applications/yazi.desktop` with `Terminal=true`, `Exec=yazi %f` and
  `MimeType=inode/directory`. `Terminal=true` means *the desktop* starts a terminal, and on Omarchy that
  is `xdg-terminal-exec` (present: `/usr/bin/xdg-terminal-exec`, preferring `foot` from
  `/usr/share/omarchy/default/xdg-terminal-exec/hyprland-xdg-terminals.list`). So the launcher uses the
  same command, with the app-id `org.omarchy.yazi`.
- **`xdg-open` runs a desktop entry's `Exec` in the foreground and waits for it.** xdg-utils 1.2.1
  (`/usr/bin/xdg-open`, the generic path reachable on a bare Hyprland session) ends `search_desktop_file`
  in `env "$command" "$@"` — no fork into the background, because the entry it expects is a file manager
  that daemonises the way `nautilus --new-window` does. Measured with this plugin's entry installed and
  the window up: `timeout 10 xdg-open ~/Dokumente` returned **124** (still waiting), while the window
  *Yazi: Dokumente* was open and correct; the same command returned 0 the moment the window was closed.
  `uwsm-app` is what it waited on (`time uwsm-app -- sleep 4` → 4.0 s: it stays for the app's lifetime).
  `gio open` does **not** wait (GLib spawns and returns — measured: the window opens and the command exits
  immediately), and the bus service spawns detached with `start_new_session`. Hence the entry's
  `--detach`: a caller that waits gets its exit status at once and the window outlives it.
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
- **The session bus on this box is `dbus-broker`**, and its activation is what decides the file-manager
  question. `busctl --user` lists `org.freedesktop.FileManager1` as *activatable* with no owner even while
  Nautilus is running (`/usr/bin/nautilus --gapplication-service`), and the system activation file
  `/usr/share/dbus-1/services/org.freedesktop.FileManager1.service` points at that Nautilus. Installing our
  own file with the same name into `$XDG_DATA_HOME/dbus-1/services` makes the bus use ours: measured by
  watching the bus's own log, `dbus-broker-launch` reports *"Ignoring duplicate name
  'org.freedesktop.FileManager1' in service file '/usr/share/…'"* — the `/usr/share` file is the duplicate
  it drops, so the user-level one won. A second service started by hand then exits 3 with "is already
  owned", and a request with nobody running activates ours and opens the folder (both asserted on a private
  `dbus-run-session` in `tests/test_integration_filemanager1.py`).
- **`dbus-python` releases a bus name whose `BusName` object is dropped.** The first version of the service
  printed that it was serving and then handed the name straight back, so the next request activated
  Nautilus again — a failure that looks exactly like "the plugin does not work" while the service's own log
  says it is fine. The name object is now held for the lifetime of the loop.
- **Owning the name needs a systemd user unit on this desktop, not only the activation file.** The session
  bus here is **dbus-broker**, which builds its activation units when it *starts*: a `.service` file that
  appears later is read (the bus logs the `/usr/share` one as the duplicate it ignores, so ours wins) but
  there is no unit for it, so a request that needs activating sits and waits. Measured: after installing
  only the activation file, `gdbus call … ShowItems` hung until its timeout, with nothing in the journal and
  no unit started; the same call with `~/.config/systemd/user/omarchy-yazi-filemanager1.service` enabled and
  active opened the folder in yazi on the first try. So the plugin installs both: the unit owns the name from
  the session start (and on the next login, and every one after), the activation file remains for a bus that
  does honour a new file, and `status` reports which of them is answering.
- **A service that exits leaves a name the bus cannot activate again.** The idle timeout that keeps a
  hand-run service from lingering is wrong under systemd for the reason above: with the name free and no
  unit to start, "show in folder" would hang until something restarted it. The unit therefore asks for
  `--idle-timeout 0` ("until the session ends") and systemd owns the lifetime; the timeout still applies to
  a service started by hand or by a plain dbus-daemon, where activation is dynamic and a later request
  starts it again.
- **"Which program owns the name" cannot be answered from `/proc/<pid>/exe` for a Python service.** Our
  service's executable is the interpreter, so `status` identifies it by its *command line* — otherwise it
  reported our own service as somebody else's and told the user a request would go elsewhere.
- **Nautilus stays installed.** Removing a package is the user's decision, not an installer's, and other
  parts of Omarchy still reference it. `status` prints whichever application currently answers for
  `inode/directory`, so the state is never guessed.
- **`$XDG_CONFIG_HOME/xdg-desktop-portal/portals.conf` is not read; the desktop-suffixed name is.** The
  portal's documentation lists the generic name under `$XDG_CONFIG_HOME`, and writing only that produced no
  change at all — `xdg-desktop-portal` (1.22.1-2) kept using `gtk.portal` for `FileChooser`. With
  `G_MESSAGES_DEBUG=all` the search order is visible: it tries
  `…/.config/xdg-desktop-portal/hyprland-portals.conf` (finding it, because `XDG_CURRENT_DESKTOP=Hyprland`),
  then falls back to `portals.conf` in `/etc/xdg`, `/home/…/.local/share`, `/usr/local/share` and
  `/usr/share` — never in `$XDG_CONFIG_HOME`. With our key in `hyprland-portals.conf` the same log says
  `Found 'termfilechooser' in configuration for org.freedesktop.impl.portal.FileChooser` and
  `Using termfilechooser.portal … (interface specific config)`. Hence `PORTALS_CONF` in `install.sh` and
  `PORTALS_CONF_NAME` in the CLI, and a regression test that pins the name.
- **`GTK_USE_PORTAL=1` is what makes a GTK 3 application ask at all.** `zenity --file-selection` (GTK 3)
  drew an `xdg-desktop-portal-gtk` dialog with the portal preference in place and the variable unset; with
  the variable set it opened the yazi chooser. GTK 4 uses the portal without it. `hl.env` in the Hyprland
  config reaches applications the compositor spawns (verified by reading `/proc/<pid>/environ` of a process
  started through `hyprctl`'s dispatcher); `hyprctl setenv` does not, which is why the variable lives in the
  fragment and not in a runtime call.
- **`xdg-terminal-exec --app-id=…` is honoured, and it is what the float rule matches.** foot's desktop
  entry supports `--app-id` (checked with `xdg-terminal-exec --print-cmd --app-id=yazi-chooser yazi`, which
  prints `foot --app-id=yazi-chooser -e yazi`; `--title` is *not* supported and is swallowed into the
  command, which is why the app-id is used and the title is not). The chooser window then appears as
  `class=yazi-chooser`, 875×600 and floating under Omarchy's own `floating-window` tag, while the terminal
  yazi is launched in stays `class=foot` and tiled.
- **The route works end to end without a toolkit being touched.** `zenity --file-selection` started by the
  compositor (so with `GTK_USE_PORTAL=1` inherited, no per-application environment) opened a floating
  `yazi-chooser` window; pressing Enter on an entry wrote the path and zenity printed
  `~/3d-models`. The backend's own log for that request:
  `dbus: unknown option accept_label` / `modal` / `filters` — options it warns about and ignores, which is
  how a request for a *file* still ends in a directory being openable in yazi.

## The live install, on this machine

- `yazi 26.9.1` installed from `extra` (`pkexec pacman -S --needed yazi`, i.e. with the user's own
  authorization — the plugin's installer never does this).
- `./install.sh` run as the user: CLI and launcher symlinked into `~/.local/bin`, `inode/directory` set to
  `yazi.desktop`, the bindings fragment copied into `~/.config/hypr/` and required from `hyprland.lua`,
  the flavor generated from the applied theme, `hyprctl reload` run, and `omarchy-yazi status` printed at
  the end as the install's own report.
- `omarchy-yazi status` after it: which theme is applied, whether the flavor is current, what opens a
  folder, who answers "show in folder", where a file dialog comes from, whether both bindings are wired.
- The portal backend on this machine is a build of `xdg-desktop-portal-termfilechooser` 1.5.0 in
  `~/.local/libexec` (meson/ninja in a venv; the AUR package is the alternative). `install.sh` found it
  there, wrote the portal definition into `~/.local/share/xdg-desktop-portal/portals` because `/usr/share`
  has none, and `status` reports that path — which is the branch a packaged install would not exercise.

## What needs a person at the machine

One thing a script cannot honestly claim, plus one it can only half-check.

1. **A real folder opening in yazi — measured here, for both routes.** `gio open ~/Downloads` opened a
   window titled *Yazi: Downloads*. `xdg-open ~/Downloads` opened the same window through this plugin's
   entry, and the running `yazi` process's `/proc/<pid>/cwd` was the directory `~/Downloads` points at
   (it is a symlink into the user's Nextcloud folder here) — i.e. the directory asked for, resolved, which
   is the strongest evidence available without a person watching. Before the entry and the launcher's path
   argument existed, that same command produced no window at all and
   `Error: Inappropriate ioctl for device (os error 25)`. Since 0.1.2 it also *returns*: the same command
   finishes in milliseconds and the window it started is still open afterwards, which is the half that
   `timeout 10 xdg-open …` → 124 used to fail.
2. **An application asking the bus to show a file — measured with the call itself.**
   `gdbus call --session --dest org.freedesktop.FileManager1 … ShowItems "['file://…/Downloads']" ""` is the
   request a browser's "Show in folder" makes. With the unit active it replied `()`, the service logged
   `ShowItems: asked for 1 window(s)`, a window `org.omarchy.yazi` titled *Yazi: Downloads* appeared, and
   that `yazi`'s `/proc/<pid>/cwd` was the resolved directory. The service stayed `active` afterwards
   (`--idle-timeout 0`), so the name it owns is not a name a later request would hang on.
3. **A *save* dialog finishing.** A `zenity --file-selection --save` request does open the chooser (the
   window, the app-id and the float rule all verified), but writing a name into a file that does not exist
   yet is the backend's "help file" path, and the selection was not completed by hand here. The open route
   is measured end to end; the save route is measured up to the dialog.
4. **The keys reaching the launcher.** `SUPER + SHIFT + F` and `SUPER + ALT + SHIFT + F` after the
   `hyprctl reload` the installer ran: yazi must appear in the home directory and in the active terminal's
   directory respectively. A binding only exists once the config has been loaded, and only a keypress
   exercises Hyprland's dispatcher end to end — the launcher's argv is pinned by the e2e suite, the
   dispatcher's behaviour is not something a script here can press.

Where a check could not be made, this file says so rather than implying otherwise. In particular the e2e
suite asserts yazi's desktop entry *when the package is installed* and prints a note when it is not
(CI has no yazi), and the installer's missing-package branch is pinned statically (the message names
`omarchy pkg add yazi`, and the installer contains no `pacman`/`sudo`/`pkexec` at all) because simulating
"yazi is absent" would mean taking `/usr/bin` away from the script under test.
