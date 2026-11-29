"""Regression tests: the promises that are invisible in a working install.

Every check here scans the real files. A theme hook that quietly rewrote the user's `theme.toml`, an
installer that reached for root, a launcher that opens a *different* terminal than a double-clicked folder
would — none of those break a first run, and all of them are the kind of thing that is only noticed
months later. `bin/bindings.lua` is exempt from mutation testing for its own reason (no Lua engine); this
is where what it must do is pinned instead.
"""
import ast
import json
import pathlib
import re
import subprocess
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
CLI = REPO / "bin" / "omarchy-yazi"
LAUNCHER = REPO / "bin" / "omarchy-launch-yazi"
BINDINGS = REPO / "bin" / "bindings.lua"
HOOK = REPO / "hooks" / "yazi-theme-set"
INSTALL = REPO / "install.sh"
MANIFEST = REPO / "manifest.json"
CHANGELOG = REPO / "CHANGELOG.md"
POLICY = REPO / "policy.json"
MUTATION = REPO / "tests" / "mutation.json"


def text(path: pathlib.Path) -> str:
    return path.read_text()


def code_only(path: pathlib.Path) -> str:
    """A shell script's executable lines: comments are documentation, not behaviour.

    Several guards below are about what a script *does* — never installing a package, claiming one mime
    type, using the desktop's terminal rather than a hardcoded one — and a comment explaining why is
    exactly the wrong place to trip over. (The comments in these files name `sudo`, `foot` and
    `omarchy hook install` precisely because they are explaining why they are not used.)
    """
    return "\n".join(line for line in text(path).splitlines() if not line.lstrip().startswith("#"))


def string_literals(path: pathlib.Path) -> list[str]:
    """Every string constant in a Python file, docstrings excluded.

    The other half of the same problem: the CLI's module docstring says "no yazi.toml, no keymap.toml",
    which is the promise, and a scan of the raw text cannot tell a promise from an implementation.
    """
    tree = ast.parse(text(path))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node, clean=False)
            if doc is not None:
                docstrings.add(doc)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value not in docstrings:
                out.append(node.value)
    return out


def body_count(body: str, needle: str) -> int:
    return body.count(needle)


class VersionCase(unittest.TestCase):
    def test_the_three_version_strings_agree(self):
        # One release, one version: the CLI is what a user quotes in a bug report, the manifest is what
        # Omarchy's plugin system reads, and the changelog is what says what changed.
        manifest = json.loads(text(MANIFEST))
        headings = re.findall(r"^##\s*\[?v?([0-9]+\.[0-9]+\.[0-9]+)", text(CHANGELOG), re.M)
        self.assertEqual(manifest["version"], headings[0])
        self.assertIn(f'VERSION = "{manifest["version"]}"', text(CLI))


class ThemeFileCase(unittest.TestCase):
    """What the CLI may write, and what it must never even name."""

    def setUp(self):
        self.body = text(CLI)
        self.literals = string_literals(CLI)

    def test_it_never_names_the_other_two_config_files(self):
        # yazi's `yazi.toml` (general config) and `keymap.toml` (keys) are the user's too, and this plugin
        # has no business in either: a file manager plugin that silently changed previewers or keys would
        # be doing something nobody asked for. The module docstring says so in words; this checks the code.
        for forbidden in ("yazi.toml", "keymap.toml", "init.lua"):
            self.assertFalse([value for value in self.literals if forbidden in value],
                             f"{forbidden} is named in code, not just in the promise")

    def test_the_only_file_it_writes_unaided_is_its_own_flavor(self):
        # One write goes straight to disk (the flavor, which is ours, marked as ours), and every write to
        # the user's theme.toml goes through `write_if_changed`.
        self.assertEqual(body_count(self.body, "path.write_text("), 1,
                         "a bare write somewhere means a file can be rewritten without the guard")
        self.assertEqual(body_count(self.body, "write_if_changed("), 3,
                         "one definition, two call sites: the flavor and theme.toml")

    def test_both_write_targets_are_the_two_paths_this_plugin_owns_a_reason_for(self):
        self.assertIn("flavor_path(config)", self.body)
        self.assertIn("theme_path(config)", self.body)

    def test_a_user_choice_can_only_be_overruled_by_the_flag(self):
        # `select()` is the function that decides; the only call sites pass `force=args.force`, and
        # `--force` is the only way that is ever true — so no hook or script can replace a flavor the user
        # chose by accident.
        self.assertEqual(body_count(self.body, "select("), 3, "one definition, two call sites")
        self.assertIn("force=args.force", self.body)
        self.assertIn('"--force"', self.body)

    def test_the_hook_never_passes_force(self):
        # Deliberate and separate: the hook runs unattended, so it must be unable to overrule anything.
        self.assertNotIn("--force", code_only(HOOK))


class BindingsCase(unittest.TestCase):
    def setUp(self):
        self.body = text(BINDINGS)

    def test_both_omarchy_keys_are_rebound(self):
        self.assertIn('o.rebind("SUPER + SHIFT + F"', self.body)
        self.assertIn('o.rebind("SUPER + ALT + SHIFT + F"', self.body)

    def test_it_rebinds_rather_than_binds(self):
        # Both keys already carry Omarchy's own binding: adding a second one would leave two bindings on
        # one key, and which fires would be registration order.
        self.assertNotIn("o.bind(", self.body)

    def test_the_launcher_it_names_exists(self):
        for value in ("yazi", "yazi --cwd"):
            self.assertIn(f'omarchy = "{value}"', self.body)
        self.assertTrue(LAUNCHER.exists(), "the binding names a launcher this plugin does not ship")

    def test_the_file_does_not_hardcode_where_the_checkout_lives(self):
        # The fragment is copied into ~/.config/hypr: an absolute path to this checkout would break the
        # moment the repo moves, and would be wrong for another user of the same plugin.
        self.assertNotIn("/home/", self.body)
        self.assertNotIn("/Work/", self.body)

    def test_it_turns_the_portal_on_for_the_applications_that_do_not_ask_it(self):
        # GTK 3 applications draw their own dialog unless the session sets this, and a dialog drawn by the
        # toolkit never reaches a portal backend. It lives in this fragment because that is the one Hyprland
        # file install.sh owns — and it goes away with it on uninstall.
        self.assertIn('hl.env("GTK_USE_PORTAL", "1")', self.body)

    def test_only_the_chooser_window_gets_the_dialog_treatment(self):
        # The chooser is started with `--app-id=yazi-chooser` (install.sh's TERMCMD), so this rule catches it
        # and nothing else: yazi opened by keybinding keeps Omarchy's terminal handling and stays tiled.
        self.assertIn('o.window({ class = "^yazi-chooser$" }', self.body)
        self.assertIn("--app-id=yazi-chooser", code_only(INSTALL),
                      "the rule matches an app-id the chooser is never started with")
        self.assertNotIn('class = "^foot$"', self.body)


class LauncherCase(unittest.TestCase):
    def setUp(self):
        self.body = code_only(LAUNCHER)

    def test_it_uses_the_same_mechanism_a_desktop_entry_does(self):
        # `xdg-terminal-exec` is what runs a `Terminal=true` entry, so a keybinding and a double-clicked
        # folder start yazi identically, in whatever terminal Omarchy is configured to prefer.
        self.assertIn("xdg-terminal-exec", self.body)
        self.assertNotIn("foot", self.body)

    def test_the_app_id_is_the_one_omarchy_treats_as_a_first_class_app(self):
        self.assertIn('APP_ID="org.omarchy.yazi"', self.body)
        self.assertEqual(body_count(self.body, "--app-id="), 1,
                         "every launch path must carry the app-id, and there is one launch path")

    def test_the_argument_it_is_given_is_the_directory_it_opens(self):
        # `Exec=… %f` in the desktop entry: the flag that did not exist at first, and whose absence meant
        # `xdg-open ~/Downloads` opened the home directory instead of Downloads.
        self.assertIn('if [[ -d ${1} ]]', self.body)
        self.assertIn('dir="${1}"', self.body)
        self.assertIn('dirname "${1}"', self.body)

    def test_the_cwd_mode_asks_omarchy_and_falls_back_to_home(self):
        self.assertIn("omarchy-cmd-terminal-cwd", self.body)
        self.assertIn("command -v omarchy-cmd-terminal-cwd", self.body)
        self.assertIn('dir="$HOME"', self.body)

    def test_it_execs_rather_than_spawns(self):
        # `exec` matters: a wrapper that stayed alive would leave a shell process per file manager window,
        # and would hold the terminal's foreground while yazi runs.
        self.assertEqual(body_count(self.body, "exec setsid"), 1)

    def test_it_can_hand_over_to_a_detached_copy(self):
        # A caller that runs this launcher in the foreground waits for `uwsm-app`, which stays for the
        # window's lifetime — measured: `timeout 10 xdg-open ~/Dokumente` returned 124 while the window was
        # open, because xdg-utils runs an entry's `Exec` with `env` and waits (it assumes a file manager
        # that daemonises, as Nautilus does). `--detach` re-invokes this same file in a session of its own,
        # so the one launch line below is still the only launch line, and the caller gets its status at once.
        self.assertIn("if [[ ${1:-} == --detach ]]", self.body)
        self.assertIn('setsid "$0" "$@" </dev/null >/dev/null &', self.body)
        # Read before the argument becomes a directory: `omarchy-launch-yazi --detach ~/Downloads` must
        # open Downloads, not a directory called `--detach`.
        self.assertLess(self.body.index("--detach"), self.body.index("if [[ -d ${1} ]]"),
                        "the flag has to be read before the argument is read as a path")


class DesktopEntryCase(unittest.TestCase):
    """The entry this plugin installs, and the search order that puts it in front of the package's.

    Why an own entry exists at all: the package's says `Terminal=true`, and while glib-based callers spawn a
    terminal for that, `xdg-open` does not — it ran bare `yazi` and yazi died with "Inappropriate ioctl for
    device". Measured, see docs/VERIFICATION.md. Ours runs the launcher with `Terminal=false` because the
    launcher is what starts the terminal, so the same route works for every caller.
    """

    def setUp(self):
        self.text = text(REPO / "share" / "yazi.desktop")

    def test_it_spawns_the_terminal_itself_rather_than_asking_the_desktop_to(self):
        self.assertIn("Terminal=false", self.text)
        self.assertNotIn("Terminal=true", self.text)

    def test_it_runs_the_launcher_not_yazi_directly(self):
        # `Exec=yazi %f` with no terminal attached is exactly the failure this file exists to avoid.
        self.assertIn("Exec=omarchy-launch-yazi --detach %f", self.text)
        self.assertNotIn("Exec=yazi", self.text)
        self.assertTrue((REPO / "bin" / "omarchy-launch-yazi").exists())

    def test_it_asks_for_the_detached_launcher_and_that_flag_exists(self):
        # The entry is what a *waiting* caller runs (xdg-open's generic path runs it with `env` and waits),
        # so it must not be handed the foreground form — and the flag it names has to be one the launcher
        # implements, or every folder would be opened as a path called `--detach`.
        self.assertIn("--detach", self.text)
        self.assertIn("--detach", code_only(REPO / "bin" / "omarchy-launch-yazi"))

    def test_it_claims_the_folder_mime_type_and_nothing_else(self):
        mimetype = re.search(r"^MimeType=(.*)$", self.text, re.MULTILINE).group(1)
        self.assertEqual(mimetype.strip(), "inode/directory")

    def test_it_is_marked_as_ours(self):
        # The installer and the uninstall both decide "is this ours?" from the first line, so a user's own
        # yazi.desktop is never overwritten or deleted.
        self.assertTrue(self.text.startswith("# generated by omarchy-yazi"))

    def test_it_is_a_valid_desktop_entry(self):
        # A malformed entry silently stops being found; the package that ships one has the validator.
        try:
            result = subprocess.run(["desktop-file-validate", str(REPO / "share" / "yazi.desktop")],
                                    capture_output=True, text=True)
        except FileNotFoundError:
            self.skipTest("desktop-file-validate is not installed here")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class FileManagerServiceCase(unittest.TestCase):
    """The service's promises that only show up in the files around it."""

    def setUp(self):
        self.service = text(REPO / "bin" / "omarchy-yazi-filemanager1")
        self.installer = code_only(INSTALL)
        self.cli = text(CLI)

    def test_the_bus_name_is_the_same_in_all_three_files(self):
        # The service owns it, the CLI reports who owns it, and the installer writes the activation file for
        # it. A drift between any two of those is a feature that silently stops working.
        name = "org.freedesktop.FileManager1"
        self.assertIn(f'BUS_NAME = "{name}"', self.service)
        self.assertIn(f'FM1_BUS_NAME = "{name}"', self.cli)
        self.assertIn(f'BUS_NAME="{name}"', self.installer)

    def test_the_interpreter_is_pinned_and_the_installer_checks_it(self):
        # The bus starts this process, so there is no shell to inherit a `python3` from — and the libraries it
        # needs live with the system Python. Both halves of that are asserted: the pin, and the check.
        self.assertTrue(self.service.startswith("#!/usr/bin/python3\n"))
        self.assertIn("/usr/bin/python3 -c 'import dbus, gi'", self.installer)
        self.assertIn("omarchy pkg add python-dbus python-gobject", self.installer)

    def test_the_activation_file_is_written_for_the_user_s_data_directory(self):
        # The whole mechanism: same name as the package's file, earlier in the search order.
        self.assertIn('DBUS_DEST="$DATA_HOME/dbus-1/services/org.freedesktop.FileManager1.service"',
                      self.installer)
        self.assertIn("[D-BUS Service]", self.installer)
        self.assertIn("Exec=%s", self.installer)

    def test_it_opens_the_same_launcher_the_binding_does(self):
        launcher = "omarchy-launch-yazi"
        self.assertIn(f'LAUNCHER = "{launcher}"', self.service)
        self.assertTrue((REPO / "bin" / launcher).exists())
        self.assertIn(f'-- {launcher.removeprefix("omarchy-launch-")}', text(REPO / "bin" / launcher))

    def test_it_never_installs_anything_or_reaches_for_root(self):
        # The service answers requests; it is not an installer, and a request must never be able to run one.
        for forbidden in ("sudo", "pkexec", "pacman", "pip install", "apt-get"):
            self.assertNotIn(forbidden, self.service, f"the service mentions {forbidden}")

    def test_the_unit_keeps_the_name_owned_rather_than_letting_the_service_time_out(self):
        unit = text(REPO / "share" / "omarchy-yazi-filemanager1.service")
        self.assertIn("--idle-timeout 0", unit)
        self.assertIn("WantedBy=default.target", unit)
        self.assertIn("PartOf=graphical-session.target", unit)
        self.assertTrue(unit.startswith("# generated by omarchy-yazi\n"),
                        "the installer and the uninstall decide ownership from the first line")

    def test_losing_the_name_is_reported_rather_than_queued(self):
        self.assertIn("do_not_queue=True", self.service)
        self.assertIn("is already owned", self.service)


class InstallerCase(unittest.TestCase):
    def setUp(self):
        self.body = code_only(INSTALL)

    def test_it_never_reaches_for_root(self):
        # The whole point of this plugin's install path: symlinks into a user bin directory, a per-user
        # mime setting and a config edit. A `sudo` here would be the plugin asking for the machine.
        for forbidden in ("sudo", "pkexec", "pacman -S"):
            self.assertNotIn(forbidden, self.body, f"the installer uses {forbidden}")

    def test_the_bin_directory_defaults_to_a_user_one(self):
        self.assertIn('BIN_DIR="${OMARCHY_YAZI_BIN:-$HOME/.local/bin}"', self.body)
        self.assertNotIn("/usr/local/bin", self.body)

    def test_it_claims_one_mime_type_and_only_that_one(self):
        # A file manager that also took over images or PDFs would be a surprise, not an integration. The
        # *call* is counted, not the mentions: the uninstall message names the command a user would use to
        # change it back, and that is text, not an action.
        self.assertEqual(body_count(self.body, 'xdg-mime default "$ENTRY" "$MIME"'), 1)
        self.assertIn('MIME="inode/directory"', self.body)
        self.assertIn('ENTRY="yazi.desktop"', self.body)

    def test_it_installs_and_removes_its_own_wiring(self):
        self.assertIn('REQUIRE_LINE=\'require("hypr.yazi-bindings")\'', self.body)
        self.assertIn("--uninstall", self.body)
        self.assertIn("omarchy hook install theme-set", self.body)
        self.assertIn("hyprctl reload", self.body)

    def test_uninstalling_only_removes_links_that_are_ours(self):
        # A file somebody else put there is not the installer's to delete — the guard is the reason to
        # readlink before removing, and it is cheap to keep.
        self.assertIn("readlink -f", self.body)
        self.assertIn("left alone", self.body)

    def test_it_does_not_install_yazi_itself(self):
        # The plugin says which command installs the package instead of taking the decision (and the root)
        # for the user.
        self.assertIn("omarchy pkg add yazi", self.body)

    def test_the_file_dialog_route_names_the_spec_s_and_the_backend_s_strings(self):
        # The interface, the backend and its bus name are not ours to invent: they are what applications ask
        # for and what the backend answers on. `status` reports against the same strings, so a drift in either
        # file is a route that stops answering without saying so.
        self.assertIn('PORTAL_IFACE="org.freedesktop.impl.portal.FileChooser"', self.body)
        self.assertIn('PORTAL_BACKEND="termfilechooser"', self.body)
        self.assertIn('PORTAL_BUS_NAME="org.freedesktop.impl.portal.desktop.termfilechooser"', self.body)

    def test_the_preference_goes_into_the_file_the_portal_actually_reads(self):
        # Measured, not assumed: the documented `portals.conf` in $XDG_CONFIG_HOME is *not* read on 1.22 —
        # only the desktop-suffixed name is. Writing the documented one alone would be a silent no-op.
        self.assertIn('PORTALS_CONF="$CONFIG_DIR/xdg-desktop-portal/hyprland-portals.conf"', self.body)
        self.assertNotIn('xdg-desktop-portal/portals.conf"', self.body)

    def test_it_names_the_backend_package_but_never_installs_it(self):
        # Same rule as yazi itself: the backend is a package, so the installer says the command and carries on.
        # A `warn` line is a message; anything else would be the installer taking the decision (and the root).
        lines = [line for line in text(INSTALL).splitlines() if "pkg aur add" in line]
        self.assertTrue(lines, "the installer never names the command that installs the backend")
        for line in lines:
            self.assertTrue(line.lstrip().startswith("warn"), f"an install, not a message: {line.strip()}")

    def test_a_missing_backend_does_not_leave_half_a_route_behind(self):
        # The installer's own `warn` branch for a missing backend is the one the shell suite exercises in a
        # throwaway HOME (tests/shell/test_install.sh, "no backend" case): an install without the backend
        # must not write a portals.conf naming a backend that is not there. What is pinned here is the shape
        # that makes it possible — one gate, before anything of the route is written.
        gate = self.body.index('if [[ -z $TERMFILECHOOSER_BIN ]]; then')
        for writing in ('add_portal_preference "$PORTALS_CONF"', '> "$TF_SERVICE"', '> "$TF_UNIT"',
                        '> "$TF_CONFIG"'):
            self.assertGreater(self.body.index(writing), gate, f"{writing} is written outside the gate")


class HookCase(unittest.TestCase):
    def setUp(self):
        self.body = code_only(HOOK)

    def test_it_only_regenerates_the_theme(self):
        # An unattended hook that could install packages or edit configs is a hook that acts on a theme
        # change; this one has exactly one job.
        self.assertIn('bin/omarchy-yazi" theme', self.body)
        for forbidden in ("pacman", "xdg-mime", "ln -s", "hook install"):
            self.assertNotIn(forbidden, self.body)

    def test_it_does_not_fail_the_theme_change(self):
        # `|| true` after the CLI: a refusal (the user chose another flavor) or a missing theme must not
        # turn a theme switch into an error in the shell's hook chain.
        self.assertIn("|| true", self.body)

    def test_it_finds_the_plugin_without_knowing_where_it_is(self):
        # `omarchy hook install` copies the file under its basename, so `dirname $0` would point at the
        # hooks directory rather than at the plugin.
        self.assertIn("OMARCHY_YAZI_DIR", self.body)
        self.assertNotIn("dirname", self.body)

    def test_an_empty_theme_argument_does_nothing(self):
        self.assertIn("exit", self.body)


class PoliciesCase(unittest.TestCase):
    def test_every_test_kind_the_repo_promises_exists(self):
        # The user's standing rule for a plugin: unit, regression, integration, e2e and shell, plus
        # mutation at 0.80 or better. A kind that is declared and not present is worse than absent.
        policy = json.loads(text(POLICY))
        patterns = {
            "unit": "tests/test_unit_*.py",
            "regression": "tests/test_regression_*.py",
            "integration": "tests/test_integration_*.py",
            "e2e": "tests/e2e/test_*.sh",
            "shell": "tests/shell/test_*.sh",
        }
        for kind in policy["tests"]["kinds"]:
            self.assertIn(kind, patterns)
            self.assertTrue(list(REPO.glob(patterns[kind])), f"no {kind} test exists")
        self.assertGreaterEqual(policy["tests"]["min_kill_rate"], 0.8)

    def test_every_mutation_target_names_a_test_that_exists(self):
        config = json.loads(text(MUTATION))
        self.assertGreaterEqual(config["min_kill_rate"], 0.8)
        self.assertTrue(config["targets"], "a mutation pass over nothing can never be green")
        for target in config["targets"]:
            self.assertTrue((REPO / target["path"]).exists(), target["path"])
            # A target's tests may be a shell one-liner (the service's is: its unit suite needs no bus and its
            # integration suite needs a real one), so what is asserted is that every test *path* in the command
            # exists — not that the argv is a list of paths.
            paths = re.findall(r"[\w./-]*tests/[\w./-]+", " ".join(target["tests"]))
            self.assertTrue(paths, f"{target['path']} names no test file at all")
            for path in paths:
                self.assertTrue((REPO / path).exists(), f"{target['path']}: {path} does not exist")


def body_count(body: str, needle: str) -> int:
    return body.count(needle)


if __name__ == "__main__":
    unittest.main()
