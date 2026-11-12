"""Integration tests: the CLI over a throwaway XDG tree, with the desktop's own commands stubbed.

The unit tests decide what a flavor looks like and what happens to `theme.toml`; this file runs the whole
command — argument parsing, the palette read, the file writes, the refusal paths and the exit codes — so
that "`omarchy-yazi theme` on a machine where the theme changed" is exercised rather than assembled.

`xdg-mime` and `yazi` are stubbed at `subprocess.run`, and *honouring the flags* is deliberate: the real
call passes `capture_output` and `text`, and a fake that ignored them would make those two flags mutants
no test can see.
"""
import contextlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import cli  # noqa: E402

yazi = cli.load()

PALETTE = """mode = "dark"
accent = "#ffcc00"
selection = "#33301a"
background = "#000000"
foreground = "#ffd700"
red = "#ffb000"
green = "#e0c000"
yellow = "#ffd700"
"""


def run(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in-process, capturing both streams."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = yazi.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class SessionCase(unittest.TestCase):
    """A throwaway state and config home, so nothing here can reach the developer's own files."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-int-"))
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))
        self.state = self.root / "state"
        self.config = self.root / "config"
        # The real layout: `current/theme` is a *link* to `themes/<name>`, and colors.toml lives inside the
        # theme it points at — which is how `theme_name()` can read the applied theme's name.
        self.theme = self.root / "themes" / "yellow"
        self.theme.mkdir(parents=True)
        (self.theme / "colors.toml").write_text(PALETTE)
        self.palette = self.state / "omarchy" / "current" / "theme" / "colors.toml"
        (self.state / "omarchy" / "current" / "theme").parent.mkdir(parents=True)
        (self.state / "omarchy" / "current" / "theme").symlink_to(self.theme)
        # Omarchy records the applied theme's name beside it, which is where `status` reads it from.
        (self.state / "omarchy" / "current" / "theme.name").write_text("yellow-on-black\n")
        self.calls = []
        self.mime_answer = "yazi.desktop\n"
        self.yazi_answer = "Yazi\n    Version: 26.9.1 (Arch Linux 2026-09-04)\n"
        # The homes are pinned in the environment, not passed as flags: that is exactly the shape the
        # theme-set hook and the installer run in, so the path the tests exercise is the production one.
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state),
                                           "XDG_CONFIG_HOME": str(self.config)})
        env.start()
        self.addCleanup(env.stop)
        patcher = mock.patch("subprocess.run", self.fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)
        which = mock.patch("shutil.which", self.fake_which)
        which.start()
        self.addCleanup(which.stop)

    def fake_which(self, name: str) -> str:
        """`yazi` and `xdg-mime` exist, everything else does not — the flags are read off the calls."""
        return {"yazi": "/usr/bin/yazi", "xdg-mime": "/usr/bin/xdg-mime"}.get(name, "")

    def fake_run(self, argv, **kwargs):
        self.calls.append(list(argv))
        if not (kwargs.get("capture_output") and kwargs.get("text")):
            return mock.Mock(stdout=None)
        if argv[:2] == ["yazi", "--version"]:
            return mock.Mock(stdout=self.yazi_answer)
        if argv[:2] == ["xdg-mime", "query"]:
            return mock.Mock(stdout=self.mime_answer)
        return mock.Mock(stdout="")

    def theme_argv(self, *extra: str) -> tuple[int, str, str]:
        return run("theme", *extra)

    def status_argv(self, *extra: str) -> tuple[int, str, str]:
        return run("status", *extra)


class ThemeCommandCase(SessionCase):
    def test_the_flavor_is_generated_and_selected(self):
        code, out, _err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_OK)
        flavor = self.config / "yazi/flavors/omarchy.yazi/flavor.toml"
        self.assertTrue(flavor.exists())
        self.assertIn("#ffcc00", flavor.read_text())
        self.assertEqual((self.config / "yazi/theme.toml").read_text(),
                         '[flavor]\ndark = "omarchy"\n')
        self.assertIn("flavor written", out)

    def test_running_twice_changes_nothing_the_second_time(self):
        # The theme-set hook runs on every theme change, so the second run has to be a no-op (or it would
        # rewrite the user's theme.toml — and touch its mtime — every time).
        self.theme_argv()
        flavor = self.config / "yazi/flavors/omarchy.yazi/flavor.toml"
        theme = self.config / "yazi/theme.toml"
        before = (flavor.stat().st_mtime_ns, theme.stat().st_mtime_ns)
        code, out, _err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertEqual((flavor.stat().st_mtime_ns, theme.stat().st_mtime_ns), before)
        self.assertIn("already current", out)
        self.assertIn("theme.toml already", out)

    def test_a_theme_change_replaces_the_flavor(self):
        self.theme_argv()
        (self.theme / "colors.toml").write_text(PALETTE.replace("#ffcc00", "#00ffcc"))
        code, out, _err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertIn("#00ffcc", (self.config / "yazi/flavors/omarchy.yazi/flavor.toml").read_text())
        self.assertIn("flavor written", out)

    def test_the_users_own_styles_are_kept_when_the_flavor_is_selected(self):
        target = self.config / "yazi/theme.toml"
        target.parent.mkdir(parents=True)
        target.write_text('cwd = { fg = "#123456" }\n\n[mgr]\nshow_hidden = true\n')
        code, _out, _err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_OK)
        text = target.read_text()
        self.assertIn('cwd = { fg = "#123456" }', text)
        self.assertIn("[mgr]", text)
        self.assertIn('dark = "omarchy"', text)

    def test_a_foreign_flavor_is_refused_and_left_alone(self):
        target = self.config / "yazi/theme.toml"
        target.parent.mkdir(parents=True)
        target.write_text('[flavor]\ndark = "catppuccin-mocha"\n')
        code, _out, err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_REFUSED)
        self.assertEqual(target.read_text(), '[flavor]\ndark = "catppuccin-mocha"\n')
        self.assertIn("refused to change the flavor selection", err)
        self.assertIn("catppuccin-mocha", err)
        self.assertTrue((self.config / "yazi/flavors/omarchy.yazi/flavor.toml").exists(),
                        "the flavor is still written: it is ours, and the choice may be temporary")

    def test_force_replaces_a_foreign_flavor(self):
        target = self.config / "yazi/theme.toml"
        target.parent.mkdir(parents=True)
        target.write_text('[flavor]\ndark = "catppuccin-mocha"\n')
        code, _out, _err = self.theme_argv("--force")
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertEqual(target.read_text(), '[flavor]\ndark = "omarchy"\n')

    def test_a_light_theme_fills_the_light_slot(self):
        (self.theme / "colors.toml").write_text('mode = "light"\naccent = "#0011ff"\n')
        code, _out, _err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertEqual((self.config / "yazi/theme.toml").read_text(),
                         '[flavor]\nlight = "omarchy"\n')

    def test_a_dry_run_prints_the_flavor_and_writes_nothing(self):
        code, out, err = self.theme_argv("--dry-run")
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertIn("[mgr]", out)
        self.assertIn("#ffcc00", out)
        self.assertIn("would write", err)
        self.assertFalse((self.config / "yazi").exists())

    def test_the_json_answer_says_what_it_did(self):
        code, out, _err = self.theme_argv("--json")
        self.assertEqual(code, yazi.EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["flavor_written"])
        self.assertEqual(payload["theme_action"], "created")
        self.assertEqual(payload["slots"], ["dark"])
        self.assertEqual(payload["colours_read"], 8)

    def test_no_applied_theme_is_an_environment_error_not_a_traceback(self):
        (self.theme / "colors.toml").unlink()
        code, _out, err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_ENVIRONMENT)
        self.assertIn("no applied theme", err)

    def test_a_theme_with_nothing_readable_is_refused_rather_than_written(self):
        # The one thing worse than no flavor is a colourless one: it would override yazi's own defaults
        # with "inherit", and yazi would look less themed than if this plugin had never run.
        (self.theme / "colors.toml").write_text("# a theme with only comments\n")
        code, _out, err = self.theme_argv()
        self.assertEqual(code, yazi.EXIT_ENVIRONMENT)
        self.assertIn("no colours this can read", err)
        self.assertFalse((self.config / "yazi/flavors/omarchy.yazi/flavor.toml").exists())

    def test_the_palette_is_read_from_the_applied_theme_by_default(self):
        code, _out, _err = run("theme")
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertTrue((self.config / "yazi/flavors/omarchy.yazi/flavor.toml").exists())

    def test_the_home_flags_over_ride_the_environment(self):
        # The flags exist for a test tree and for a dev run against another config; they are global
        # options, so they come before the subcommand.
        other = self.root / "other-config"
        code, _out, _err = run("--config-home", str(other), "theme")
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertTrue((other / "yazi/flavors/omarchy.yazi/flavor.toml").exists())
        self.assertFalse((self.config / "yazi").exists())


class StatusCommandCase(SessionCase):
    def test_it_reports_the_whole_chain(self):
        self.theme_argv()
        code, out, _err = self.status_argv()
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertIn("omarchy-yazi", out)
        self.assertIn("yazi 26.9.1", out)
        self.assertIn("applied theme: yellow", out)
        self.assertIn("current", out)
        self.assertIn("opening a folder: yazi.desktop", out)

    def test_the_json_answer_is_the_payload_the_installer_verifies(self):
        self.theme_argv()
        code, out, _err = self.status_argv("--json")
        self.assertEqual(code, yazi.EXIT_OK)
        payload = json.loads(out)
        self.assertEqual(payload["applied_theme"], "yellow-on-black",
                         "the name Omarchy recorded, not the basename of whatever the link happens to point at")
        self.assertTrue(payload["flavor_present"])
        self.assertTrue(payload["flavor_generated_by_us"])
        self.assertTrue(payload["flavor_current"])
        self.assertTrue(payload["directory_handler_is_yazi"])
        self.assertEqual(payload["theme_toml_action"], "already")
        self.assertEqual(payload["yazi"], "26.9.1")

    def test_a_stale_flavor_is_reported_as_stale(self):
        self.theme_argv()
        (self.theme / "colors.toml").write_text(PALETTE.replace("#ffcc00", "#00ffcc"))
        code, out, _err = self.status_argv("--json")
        self.assertEqual(code, yazi.EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["flavor_present"])
        self.assertFalse(payload["flavor_current"])

    def test_nothing_generated_yet_says_what_to_run(self):
        code, human, _err = run("status")
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertIn("not generated yet", human)
        self.assertIn("omarchy-yazi theme", human)

    def test_with_no_applied_theme_nothing_is_claimed_to_be_current(self):
        # The one thing `flavor_current` cannot know without a palette: there is nothing to compare the
        # generated file against, so "current" would be a claim about a theme that is not there.
        self.theme_argv()
        (self.theme / "colors.toml").unlink()
        code, out, _err = run("status", "--json")
        self.assertEqual(code, yazi.EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["flavor_present"], "the file is still there")
        self.assertFalse(payload["palette_present"])
        self.assertFalse(payload["flavor_current"], "and it cannot be called current")

    def test_a_flavor_we_did_not_write_is_reported_rather_than_claimed(self):
        flavor = self.config / "yazi/flavors/omarchy.yazi/flavor.toml"
        flavor.parent.mkdir(parents=True)
        flavor.write_text('[mgr]\ncwd = { fg = "#fff" }\n')
        _code, human, _err = run("status")
        self.assertIn("was not written by this plugin", human)

    def test_a_desktop_that_opens_folders_with_something_else_says_so(self):
        self.mime_answer = "org.gnome.Nautilus.desktop\n"
        _code, human, _err = run("status")
        self.assertIn("org.gnome.Nautilus.desktop", human)
        self.assertIn("expected yazi.desktop", human)

    def test_missing_yazi_names_the_command_that_installs_it(self):
        self.yazi_answer = ""
        self.fake_which = lambda name: "/usr/bin/xdg-mime" if name == "xdg-mime" else ""
        with mock.patch("shutil.which", self.fake_which):
            _code, human, _err = run("status")
        self.assertIn("yazi: not installed", human)
        self.assertIn("omarchy pkg add yazi", human)

    def test_the_bindings_are_reported_from_the_hyprland_config(self):
        (self.config / "hypr").mkdir(parents=True)
        (self.config / "hypr" / "yazi-bindings.lua").write_text("o.rebind(...)\n")
        (self.config / "hypr" / "hyprland.lua").write_text('require("hypr.yazi-bindings")\n')
        code, out, _err = self.status_argv("--json")
        self.assertEqual(code, yazi.EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["bindings_installed"])
        self.assertTrue(payload["bindings_required"])

    def test_a_config_without_the_require_line_says_so(self):
        (self.config / "hypr").mkdir(parents=True)
        (self.config / "hypr" / "yazi-bindings.lua").write_text("o.rebind(...)\n")
        (self.config / "hypr" / "hyprland.lua").write_text("-- nothing here\n")
        code, out, _err = self.status_argv("--json")
        self.assertEqual(code, yazi.EXIT_OK)
        self.assertFalse(json.loads(out)["bindings_required"])


class UsageCase(SessionCase):
    def test_no_subcommand_is_a_usage_error(self):
        code, _out, err = run()
        self.assertEqual(code, yazi.EXIT_USAGE)
        self.assertIn("theme", err)
        self.assertIn("status", err)

    def test_the_version_is_reported(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as raised:
                yazi.main(["--version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), yazi.VERSION)


class PathCase(SessionCase):
    def test_the_cli_reads_the_applied_theme_from_the_state_home_it_is_given(self):
        # The state home is an environment variable in production and a flag here: this pins that the
        # flag is what reaches the file system, so a test tree can never mix with the real one.
        self.assertEqual(yazi.palette_path(self.state), self.palette)
        self.assertEqual(self.palette.read_text(), PALETTE)
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)}):
            self.assertEqual(yazi.palette_path(), self.palette)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config)}):
            self.assertEqual(yazi.theme_path(), self.config / "yazi" / "theme.toml")


if __name__ == "__main__":
    unittest.main()
