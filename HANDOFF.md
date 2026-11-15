# Handoff — omarchy-yazi, the file-manager routes

Written 2026-11-12 ~22:50 CET, because the session had to stop mid-flight. Everything below is what is
*actually* on disk and on this machine, with the commands to re-check it.

## The ask this session answered

> "can you make yazi also the default file manager when another application request file manager?"

Four routes now end in one launcher (`bin/omarchy-launch-yazi`), so none of them can drift apart:

| route | who uses it | wired by |
|---|---|---|
| `SUPER + SHIFT + F` / `SUPER + ALT + SHIFT + F` | you | `bin/bindings.lua` → `~/.config/hypr/yazi-bindings.lua` + a `require` line |
| `xdg-open <dir>`, `inode/directory` | `xdg-open`, portals, "open folder" | our own `~/.local/share/applications/yazi.desktop` (`Exec=omarchy-launch-yazi %f`, `Terminal=false`) |
| **"show in folder"** — `org.freedesktop.FileManager1` | browsers, download managers, `xdg-desktop-portal` `OpenDirectory` | `bin/omarchy-yazi-filemanager1` + a systemd **user unit** + a D-Bus activation file |
| theme changes | — | `hooks/yazi-theme-set` regenerates the flavor |

## State: live on this machine, and working

- `yazi 26.9.1` installed; `omarchy-yazi` installed and **enabled** for this session and every login after.
- `systemctl --user is-active omarchy-yazi-filemanager1` → `active`.
- `omarchy-yazi status` reports, in order: applied theme `yellow-on-black`, flavor `current`, entry in effect
  `~/.local/share/applications/yazi.desktop`, `org.freedesktop.FileManager1 is held by our service`, service
  unit `active`, `keybindings: installed`.
- Verified by hand this session (with a real window each time, then killed):
  - `xdg-open ~/Downloads` → window `org.omarchy.yazi` / *Yazi: Downloads*, `yazi`'s `/proc/<pid>/cwd` = the
    directory `~/Downloads` points at.
  - `gio open ~/Documents` → same, *Yazi: Documents*.
  - `gdbus call --session --dest org.freedesktop.FileManager1 --object-path /org/freedesktop/FileManager1
    --method org.freedesktop.FileManager1.ShowItems "['file://$HOME/Downloads']" ""` → **the actual call a
    browser makes**, logged `ShowItems: asked for 1 window(s)`, window *Yazi: Downloads*, right directory.
  - The keybindings you confirmed working earlier.

## Found the hard way — do not "fix" these back

1. **`dbus-broker` cannot start a newly installed activation file.** This desktop's session bus builds its
   activation units at *startup*; a `.service` file that appears later is read (ours wins the name — the bus
   logs the `/usr/share` one as the ignored duplicate) but no unit exists, so a request that needs
   activating just hangs. Measured: activation file alone → `ShowItems` hung, nothing in the journal; with
   the systemd unit enabled → worked first try. Hence **both** are installed.
2. **`dbus-python` releases a bus name whose `BusName` object is dropped.** The first version printed
   "serving" and handed the name straight back; the next request activated Nautilus. The reference is held
   in `state["name"]`.
3. **A service that exits leaves a name nothing can activate again** (see 1) → the unit asks for
   `--idle-timeout 0` ("until the session ends"). The 300 s timeout still governs a hand-run service.
4. **A Python service cannot be identified by `/proc/<pid>/exe`** (that is the interpreter) → `status`
   matches on the **command line**, or it reports our own service as somebody else's.
5. **`Exec=yazi %f` with no terminal**: yazi dies with `Inappropriate ioctl for device (os error 25)`, which
   is exactly what `xdg-open` did with the package's `Terminal=true` entry. Our entry sets `Terminal=false`
   and runs the launcher, which starts the terminal itself.
6. **The launcher must use its argument** (the desktop entry passes `%f`): the first version always opened
   `$HOME`, which looks like it works and is wrong.

## Uncommitted work (important)

The last commit on `master` is `f5c8a5b` (the desktop-entry/argument fix). **Everything for the
bus-service work is uncommitted** as of this file: `bin/omarchy-yazi-filemanager1`,
`share/omarchy-yazi-filemanager1.service`, the installer steps, the CLI reporting, tests, docs, and
`tests/mutation.json`. A `tools/run_tests.sh` run was **in flight** when this was written; its log is

    /tmp/omarchy-yazi-final3.log      (earlier runs: /tmp/omarchy-yazi-unit.log, /tmp/omarchy-yazi-fm1.log)

Next steps, in order:

```bash
cd ~/Work/omarchy-yazi
tail -40 /tmp/omarchy-yazi-final3.log        # the verdict that was pending
bash tools/run_tests.sh                      # if it was not green: re-run and read the failure
git add -A && git commit                     # then commit; the message sketched below
```

Commit message sketch (the repo's style: an imperative subject, then what was measured):

```
Answer org.freedesktop.FileManager1, so "show in folder" reaches yazi too

inode/directory covers "open this folder"; an application asking to *show* a file calls a bus
name instead, which Nautilus answered. A service here now answers it, with a systemd user unit
because this desktop's bus (dbus-broker) cannot start an activation file it did not see at its
own startup — measured: the file alone left the call hanging, the unit made it work.

Verified with the real call (gdbus ShowItems ...), the window and yazi's resolved cwd; unit
.../regression/.../integration on a private dbus-run-session/shell/e2e all green; mutation 5
targets, all 1.00, one recorded equivalent per `|| true` in the uninstaller.
```

## Test + mutation status as of this file

- Fast kinds: green (policy 29 files / 0 failed / 0 warnings; unit 99 + 29; regression 39; integration
  26 + 9; e2e 23 + 18; shell 90 installer checks + 12 hook checks).
- Mutation (last complete run): `bin/omarchy-yazi` 24/24, `bin/omarchy-launch-yazi` 3/3,
  `hooks/yazi-theme-set` 7/7, `bin/omarchy-yazi-filemanager1` 11/11, `install.sh` 8/8 — all 1.00, with two
  documented equivalents in `install.sh` (`|| true` in the uninstaller; the entries and their measurements
  are in `tests/mutation.json`). One mutant of the service target reports as a *timeout* rather than a kill
  (a loop that never stops, so the test run exceeds the mutator's cap) — it is behaviourally broken, not
  undetected.
- The service target's test command runs **both** its suites, because the main loop and the
  do-not-queue flag only exist on a real bus.

## Decisions you may want to revisit (deliberately left to you)

- **Nautilus is still installed.** Nothing points at it any more, but it is a hard dependency of other parts
  of Omarchy, so removing it is your call: `omarchy pkg drop nautilus`. `status` names whoever answers
  either way.
- **If something else already owns the bus name when a session starts** (a running Nautilus holding
  `org.freedesktop.FileManager1`), that thing answers and our service exits saying so. `status` says who.
- **Dependencies:** the service needs `dbus-python` + PyGObject for `/usr/bin/python3` (installed here; it is
  what Nautilus' Python extensions run on). It pins `/usr/bin/python3` on purpose — the bus starts it, so
  there is no shell to inherit a `mise`-managed `python3` decision from. Missing libraries are reported by
  the installer (`omarchy pkg add python-dbus python-gobject`) and by the service itself.
- **The `omarchy-yazi` CLI is unaffected**: it still runs under whatever `python3` your PATH gives.

## Mouseless (the other half of this session's work) — done and committed

`~/Work/omarchy-mouseless` at `4fc796b`: the grid-refinement release 0.6.0 plus the mutation bookkeeping.
Full suite green on the committed tree, all 11 mutation targets ≥ 0.85, `grid.py` 21/21 at 1.00 with one
documented equivalent (the tie-break proven unobservable by a 2,428,800-comparison sweep). Nothing pending.

## The one thing only you can check

`SUPER + SHIFT + F` and `SUPER + ALT + SHIFT + F` — you confirmed both work. The bus route and the
`xdg-open`/`gio` routes were verified here with real windows; the dispatcher path is a keypress, which no
script in this repo can press.
