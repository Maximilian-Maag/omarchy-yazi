"""Unit tests: the palette → flavor mapping, and selecting the flavor in the user's own file.

Everything in `bin/omarchy-yazi` that can be decided without a machine is a pure function, and this is
where it is decided: what a colour means when a theme does not define it, what a generated flavor looks
like (it has to be *valid* TOML — yazi refuses to start on a syntax error, so a "mostly right" flavor is
a broken file manager), and what happens to `theme.toml` — the one file in this plugin that belongs to
the user rather than to the plugin.
"""
import pathlib
import shutil
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import cli  # noqa: E402

yazi = cli.load()

PALETTE = """
mode = "dark"

accent = "#ffcc00"
selection = "#33301a"
muted = "#3a3520"

background = "#000000"
lighter_background = "#1a1810"

foreground = "#ffd700"
dark_foreground = "#8a7300"
bright_foreground = "#fff2b3"

red = "#ffb000"
green = "#e0c000"
yellow = "#ffd700"
orange = "#ffa000"
"""


class PaletteCase(unittest.TestCase):
    def test_a_palette_is_read_as_key_value_pairs(self):
        palette = yazi.parse_palette(PALETTE)
        self.assertEqual(palette["accent"], "#ffcc00")
        self.assertEqual(palette["mode"], "dark")
        self.assertEqual(palette["bright_foreground"], "#fff2b3")

    def test_a_comment_after_a_value_is_not_part_of_it(self):
        # Omarchy writes `key = "#fff" # note` in some themes; a value that swallowed the comment would
        # be a colour yazi cannot parse, i.e. the whole file refused.
        palette = yazi.parse_palette('accent = "#ffcc00" # the accent\n')
        self.assertEqual(palette, {"accent": "#ffcc00"})

    def test_a_broken_line_does_not_take_the_other_colours_with_it(self):
        # Tolerance is per line, on purpose: a half-written theme should still theme what it can.
        palette = yazi.parse_palette('accent = "#ffcc00"\nthis is not a colour\nred = "#ffb000"\n')
        self.assertEqual(palette, {"accent": "#ffcc00", "red": "#ffb000"})

    def test_a_palette_with_nothing_readable_yields_nothing(self):
        self.assertEqual(yazi.parse_palette("nonsense\n# only a comment\n"), {})

    def test_a_bare_value_is_read(self):
        self.assertEqual(yazi.parse_palette("mode = dark\n"), {"mode": "dark"})

    def test_a_bare_hex_value_is_a_comment_not_a_colour(self):
        # In TOML a `#` starts a comment, so `accent = #ffcc00` is an *unquoted* value followed by a
        # comment — i.e. no value at all. Reading it as the colour would mean inventing a syntax the
        # file does not have, and the fallback route covers the theme instead.
        self.assertEqual(yazi.parse_palette("accent = #ffcc00\n"), {})

    def test_single_quotes_work_too(self):
        self.assertEqual(yazi.parse_palette("accent = '#ffcc00'\n"), {"accent": "#ffcc00"})


class ColourCase(unittest.TestCase):
    def test_the_first_defined_key_wins(self):
        self.assertEqual(yazi.colour({"muted": "#111"}, "selection", "muted"), "#111")

    def test_an_empty_value_counts_as_undefined(self):
        # `selection = ""` is a theme saying nothing rather than saying black, and treating it as black
        # would paint a highlight nobody asked for.
        self.assertEqual(yazi.colour({"selection": "", "muted": "#111"}, "selection", "muted"), "#111")

    def test_nothing_defined_falls_back_to_the_default(self):
        self.assertEqual(yazi.colour({}, "accent", default="#abcdef"), "#abcdef")
        self.assertEqual(yazi.colour({}, "accent"), "")


class StyleCase(unittest.TestCase):
    def test_only_the_parts_that_are_set_are_emitted(self):
        self.assertEqual(yazi.style(fg="#fff"), '{ fg = "#fff" }')

    def test_an_empty_colour_is_dropped_rather_than_written(self):
        # yazi reads an empty colour as "inherit from the terminal", so writing it would produce exactly
        # the unthemed window this plugin exists to avoid.
        self.assertEqual(yazi.style(fg="", bold=True), "{ bold = true }")

    def test_nothing_set_is_an_empty_table(self):
        self.assertEqual(yazi.style(), "{}")

    def test_the_order_is_fixed_so_two_runs_agree(self):
        self.assertEqual(yazi.style(bold=True, fg="#fff", bg="#000"),
                         '{ fg = "#fff", bg = "#000", bold = true }')
        self.assertEqual(yazi.style(reversed=True, italic=True), "{ italic = true, reversed = true }")


class FlavorCase(unittest.TestCase):
    def setUp(self):
        self.palette = yazi.parse_palette(PALETTE)
        self.text = yazi.flavor(self.palette)
        self.parsed = tomllib.loads(self.text)

    def test_the_generated_flavor_is_valid_toml(self):
        # The whole point of generating it: yazi refuses to start on a syntax error, so a flavor that is
        # "almost" right is a file manager that does not open.
        self.assertIsInstance(self.parsed, dict)

    def test_it_starts_with_the_marker_that_says_where_it_came_from(self):
        self.assertTrue(self.text.startswith(yazi.MARKER))

    def test_it_uses_the_theme_s_own_colours(self):
        self.assertEqual(self.parsed["mgr"]["cwd"]["fg"], "#ffcc00")
        self.assertEqual(self.parsed["tabs"]["active"]["bg"], "#ffcc00")
        self.assertEqual(self.parsed["tabs"]["active"]["fg"], "#000000")
        self.assertEqual(self.parsed["mgr"]["border_style"]["fg"], "#3a3520")

    def test_it_keeps_the_home_row_of_the_status_bar_legible(self):
        # The mode indicator is the one line a user reads without looking: the theme's own background on
        # its own accent, in every mode, rather than an inherited terminal default.
        for key in ("normal_main", "select_main", "unset_main"):
            style = self.parsed["mode"][key]
            self.assertTrue(style["fg"] and style["bg"], f"{key} has no fg/bg")

    def test_no_style_is_left_with_an_empty_colour(self):
        for section, styles in self.parsed.items():
            if not isinstance(styles, dict):
                continue
            for name, style in styles.items():
                if isinstance(style, dict):
                    for part in ("fg", "bg"):
                        self.assertNotEqual(style.get(part), "",
                                            f"[{section}] {name} writes an empty {part}")

    def test_the_styles_that_have_to_stand_out_are_bold(self):
        # A flavour that sets the right colours but no emphasis still looks flat: the cursor line, the tab
        # label and the mode indicator are the three things a user finds without reading, and every one of
        # them is bold in the shipped flavors too.
        for section, key in (("mgr", "cwd"), ("tabs", "active"), ("mode", "normal_main"),
                             ("mode", "select_main"), ("mode", "unset_main"), ("which", "cand"),
                             ("confirm", "btn_yes"), ("help", "hovered")):
            self.assertTrue(self.parsed[section][key].get("bold"),
                            f"[{section}] {key} lost its emphasis")

    def test_the_styles_that_must_not_be_bold_are_not(self):
        # The other direction, so "make everything bold" cannot pass: a border and the file list stay quiet.
        for section, key in (("mgr", "border_style"), ("status", "perm_type"), ("which", "desc"),
                             ("cmp", "border")):
            self.assertIsNone(self.parsed[section][key].get("bold"),
                              f"[{section}] {key} gained emphasis it should not have")

    def test_the_italic_hint_and_the_underlined_find_match_keep_their_style(self):
        self.assertTrue(self.parsed["input"]["hint"].get("italic"))
        self.assertTrue(self.parsed["mgr"]["find_keyword"].get("bold"))

    def test_the_separator_is_a_visible_glyph_rather_than_a_stray_character(self):
        # The generated file is UTF-8 TOML; a mangled separator is the one cosmetic bug a theme change would
        # make obvious and no colour test would catch.
        self.assertEqual(self.parsed["which"]["separator"], "  \u25b8  ")
        self.assertEqual(self.parsed["mgr"]["border_symbol"], "\u2502")

    def test_a_theme_with_only_an_accent_still_produces_a_usable_flavor(self):
        # The fallback routes, which is what makes this work for any theme rather than for the one it was
        # written against.
        minimal = yazi.flavor({"accent": "#00ff00"})
        parsed = tomllib.loads(minimal)
        self.assertEqual(parsed["mgr"]["cwd"]["fg"], "#00ff00")
        self.assertEqual(parsed["tabs"]["active"]["bg"], "#00ff00")
        self.assertNotIn("", parsed["mgr"]["cwd"].values())

    def test_a_theme_with_no_accent_at_all_still_produces_a_usable_flavor(self):
        parsed = tomllib.loads(yazi.flavor({"foreground": "#eeeeee"}))
        self.assertEqual(parsed["mgr"]["cwd"]["fg"], "#eeeeee")

    def test_an_empty_palette_produces_the_documented_defaults(self):
        parsed = tomllib.loads(yazi.flavor({}))
        self.assertEqual(parsed["mgr"]["border_style"]["fg"], "#ffffff")
        self.assertEqual(parsed["tabs"]["active"]["fg"], "#000000")

    def test_the_filetype_rules_are_themed_too(self):
        rules = self.parsed["filetype"]["rules"]
        self.assertEqual(len(rules), 7)
        self.assertEqual(rules[0]["mime"], "**/image/*")
        self.assertTrue(all(rule.get("fg") for rule in rules))

    def test_the_same_palette_always_produces_the_same_file(self):
        # Determinism is what makes `write_if_changed` able to leave the file alone (and the theme hook
        # able to run on every theme change without touching mtimes).
        self.assertEqual(self.text, yazi.flavor(yazi.parse_palette(PALETTE)))

    def test_the_preview_panel_and_the_which_menu_are_covered(self):
        # Two surfaces a first version forgot, and both are visible immediately: the spotter's border and
        # the key hint menu's candidate colour.
        self.assertEqual(self.parsed["spot"]["border"]["fg"], "#ffcc00")
        self.assertEqual(self.parsed["which"]["cand"]["fg"], "#ffcc00")
        self.assertEqual(self.parsed["which"]["desc"]["fg"], "#ffd700")


class ThemeNameCase(unittest.TestCase):
    """Where the applied theme's name comes from — a file Omarchy writes, not a symlink it may not make."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-name-"))
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))
        self.state = self.root / "state"
        (self.state / "omarchy" / "current").mkdir(parents=True)

    def test_the_recorded_name_is_the_answer(self):
        # What Omarchy's own `theme current` reports, written down when the theme is applied.
        (self.state / "omarchy" / "current" / "theme.name").write_text("yellow-on-black\n")
        self.assertEqual(yazi.theme_name(self.state), "yellow-on-black")

    def test_a_recorded_name_wins_over_the_link(self):
        # On a machine whose theme came from git, `current/theme` is a real directory; a stale link next to
        # it must not override what Omarchy recorded.
        (self.state / "omarchy" / "current" / "theme.name").write_text("yellow-on-black\n")
        (self.state / "omarchy" / "current" / "theme").symlink_to(self.root / "somewhere-else")
        self.assertEqual(yazi.theme_name(self.state), "yellow-on-black")

    def test_without_a_name_file_the_link_still_names_the_theme(self):
        (self.state / "omarchy" / "current" / "theme").symlink_to(self.root / "themes" / "gruvbox")
        self.assertEqual(yazi.theme_name(self.state), "gruvbox")

    def test_a_machine_with_neither_answers_nothing_rather_than_inventing_a_name(self):
        (self.state / "omarchy" / "current" / "theme").mkdir()
        self.assertEqual(yazi.theme_name(self.state), "")

    def test_an_empty_name_file_does_not_name_anything(self):
        (self.state / "omarchy" / "current" / "theme.name").write_text("\n")
        self.assertEqual(yazi.theme_name(self.state), "")


class SelectionSlotsCase(unittest.TestCase):
    def test_a_dark_theme_fills_the_dark_slot(self):
        self.assertEqual(yazi.selection_slots({"mode": "dark"}), ["dark"])

    def test_a_light_theme_fills_the_light_slot(self):
        self.assertEqual(yazi.selection_slots({"mode": "light"}), ["light"])

    def test_a_theme_that_says_nothing_is_treated_as_dark(self):
        # Yazi's default, and the mode Omarchy's own default themes are written for: guessing "light"
        # for a palette that does not say would apply a light flavor to a dark terminal.
        self.assertEqual(yazi.selection_slots({}), ["dark"])

    def test_the_mode_is_read_without_regard_to_case_or_spacing(self):
        self.assertEqual(yazi.selection_slots({"mode": " Light "}), ["light"])


class SelectCase(unittest.TestCase):
    """The one file that belongs to the user: every branch here is a promise about not clobbering it."""

    def test_a_missing_file_gets_only_the_flavor_section(self):
        text, action = yazi.select("", ["dark"])
        self.assertEqual(action, "created")
        self.assertEqual(text, '[flavor]\ndark = "omarchy"\n')

    def test_a_user_file_without_a_flavor_section_gets_one_appended(self):
        original = 'cwd = { fg = "#fff" }\n\n[mgr]\nshow_hidden = true\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "selected")
        self.assertTrue(text.startswith(original.rstrip("\n")))
        self.assertIn('[flavor]\ndark = "omarchy"', text)

    def test_everything_outside_the_section_survives_byte_for_byte(self):
        # The file is the user's; the only thing this plugin may change is the keys it owns. A rewrite
        # that reordered or reformatted their own styles would be a bug even if it produced valid TOML.
        original = ('# my theme\n[mgr]\ncwd = { fg = "#ff0" }\n\n[status]\nperm_sep = {}\n')
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "selected")
        for line in original.splitlines():
            self.assertIn(line, text)

    def test_an_existing_flavor_section_is_edited_not_moved(self):
        original = '[flavor]\ndark = ""\n\n[mgr]\ncwd = { fg = "#fff" }\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertEqual(text, '[flavor]\ndark = "omarchy"\n\n[mgr]\ncwd = { fg = "#fff" }\n')

    def test_a_section_already_naming_our_flavor_is_left_untouched(self):
        original = '[flavor]\ndark = "omarchy"\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "already")
        self.assertEqual(text, original, "an idempotent hook must not rewrite the user's file")

    def test_a_section_header_with_a_trailing_comment_is_still_the_section(self):
        # `[flavor] # my choice` is a valid TOML header. Missing it appended a SECOND `[flavor]` table —
        # a duplicate-table parse error, so yazi would not start — and skipped the foreign refusal.
        original = '[flavor] # my choice\ndark = "omarchy"\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "already")
        self.assertEqual(text, original)

    def test_a_commented_foreign_header_is_reported_rather_than_duplicated(self):
        original = '[flavor] # chosen\ndark = "catppuccin-mocha"\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "foreign:catppuccin-mocha")
        self.assertEqual(text, original)

    def test_appending_never_leaves_two_flavor_tables(self):
        original = '[flavor] # my choice\ndark = ""\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertEqual(text.count("[flavor]"), 1)
        tomllib.loads(text)  # a duplicate table would raise here; yazi refuses to start on invalid TOML

    def test_a_missing_key_is_added_next_to_the_others(self):
        original = '[flavor]\nlight = "something"\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertIn('light = "something"', text)
        self.assertIn('dark = "omarchy"', text)

    def test_a_foreign_flavor_is_reported_rather_than_replaced(self):
        # A user who chose another flavor made a decision; overwriting it silently is the behaviour this
        # branch exists to prevent.
        original = '[flavor]\ndark = "catppuccin-mocha"\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "foreign:catppuccin-mocha")
        self.assertEqual(text, original)

    def test_force_is_the_only_way_past_a_foreign_flavor(self):
        original = '[flavor]\ndark = "catppuccin-mocha"\n'
        text, action = yazi.select(original, ["dark"], force=True)
        self.assertEqual(action, "updated")
        self.assertEqual(text, '[flavor]\ndark = "omarchy"\n')

    def test_an_empty_selection_is_not_a_choice(self):
        # `dark = ""` is what the shipped preset looks like: nobody chose anything, so it is ours to fill.
        text, action = yazi.select('[flavor]\ndark = ""\n', ["dark"])
        self.assertEqual(action, "updated")
        self.assertIn('dark = "omarchy"', text)

    def test_a_later_section_is_not_touched_by_the_edit(self):
        original = '[mgr]\ncwd = {}\n\n[flavor]\ndark = ""\n\n[status]\nperm_sep = {}\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertEqual(text,
                         '[mgr]\ncwd = {}\n\n[flavor]\ndark = "omarchy"\n\n[status]\nperm_sep = {}\n')

    def test_the_light_slot_is_written_when_the_theme_is_light(self):
        text, _action = yazi.select("", ["light"])
        self.assertEqual(text, '[flavor]\nlight = "omarchy"\n')

    def test_a_file_without_a_trailing_newline_still_gains_one(self):
        text, action = yazi.select("[mgr]\ncwd = {}", ["dark"])
        self.assertEqual(action, "selected")
        self.assertTrue(text.endswith("\n"))

    def test_a_byte_order_mark_does_not_hide_the_flavor_section(self):
        # A theme.toml an editor saved with a UTF-8 BOM: the mark is not whitespace, so `[flavor]` on the
        # first line must still be the section — otherwise the edit appends a duplicate table (invalid TOML)
        # and reports success.
        original = "\ufeff[flavor]\ndark = \"omarchy\"\n"
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "already")
        self.assertEqual(text, original)

    def test_a_byte_order_mark_section_is_edited_rather_than_duplicated(self):
        original = "\ufeff[flavor]\ndark = \"\"\n"
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertEqual(text.count("[flavor]"), 1)
        self.assertTrue(text.startswith("\ufeff"), "the byte-order mark survives the edit")
        self.assertIn('dark = "omarchy"', text)

    def test_a_crlf_file_keeps_its_line_endings(self):
        # Everything outside `[flavor]` must survive verbatim; rewriting a CRLF file as LF would change
        # every line of the user's own file, not just the keys this plugin owns.
        original = '[flavor]\r\ndark = ""\r\n\r\n[mgr]\r\ncwd = {}\r\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertEqual(text, '[flavor]\r\ndark = "omarchy"\r\n\r\n[mgr]\r\ncwd = {}\r\n')
        self.assertEqual(text.count("\n"), text.count("\r\n"), "no bare LF is introduced")

    def test_appending_to_a_crlf_file_keeps_crlf(self):
        original = "[mgr]\r\ncwd = {}\r\n"
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "selected")
        self.assertEqual(text, '[mgr]\r\ncwd = {}\r\n\r\n[flavor]\r\ndark = "omarchy"\r\n')
        self.assertEqual(text.count("\n"), text.count("\r\n"), "no bare LF is introduced")

    def test_a_duplicated_flavor_header_reads_the_last_table(self):
        # Two `[flavor]` headers: `select`/`selected_flavor` and `line_value` must agree on which table is
        # in effect — a TOML parser (and `line_value`, which keeps the last assignment) acts on the last, so
        # reading the first would report 'already'/'foreign' for a file whose real selection differs.
        original = '[flavor]\ndark = "omarchy"\n[flavor]\ndark = "catppuccin-mocha"\n'
        self.assertEqual(yazi.selected_flavor(original, ["dark"]), ["catppuccin-mocha"])
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "foreign:catppuccin-mocha")
        self.assertEqual(text, original)

    def test_a_duplicated_header_does_not_report_already_from_the_first_table(self):
        # The first table names our flavor, the last is empty: the file does NOT select us, so reporting
        # 'already' from the first table would leave yazi unthemed while claiming success.
        original = '[flavor]\ndark = "omarchy"\n[flavor]\ndark = ""\n'
        _text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")


class FlavorStateCase(unittest.TestCase):
    """`flavor_state`: the three answers about the generated file that can be wrong, not just missing."""

    def setUp(self):
        self.palette = {"mode": "dark", "accent": "#ffcc00"}

    def test_a_file_this_plugin_wrote_is_recognised_as_ours(self):
        state = yazi.flavor_state(self.palette, yazi.flavor(self.palette), 'dark = "omarchy"\n')
        self.assertTrue(state["flavor_generated_by_us"])

    def test_a_flavor_from_somewhere_else_is_not_claimed_as_ours(self):
        state = yazi.flavor_state(self.palette, '[mgr]\ncwd = { fg = "#ff0000" }\n', "")
        self.assertFalse(state["flavor_generated_by_us"])

    def test_a_flavor_that_matches_the_applied_theme_is_current(self):
        state = yazi.flavor_state(self.palette, yazi.flavor(self.palette), 'dark = "omarchy"\n')
        self.assertTrue(state["flavor_current"])

    def test_a_flavor_from_an_earlier_theme_is_stale(self):
        # Non-empty but different: this is the case an `and` turning into an `or` would get wrong, because
        # "there is a file" would then be enough to call it current.
        state = yazi.flavor_state(self.palette, "# some other flavor\n", 'dark = "omarchy"\n')
        self.assertFalse(state["flavor_current"])

    def test_with_no_applied_theme_nothing_is_current(self):
        state = yazi.flavor_state({}, yazi.flavor(self.palette), 'dark = "omarchy"\n')
        self.assertFalse(state["flavor_current"],
                         "a file cannot be current against a theme that is not there")

    def test_a_missing_file_is_not_current(self):
        state = yazi.flavor_state(self.palette, "", "")
        self.assertFalse(state["flavor_current"])

    def test_the_selection_follows_the_theme_s_own_mode(self):
        # The key is read inside `[flavor]` — the only place yazi honours it — so the fixtures carry the
        # section a real theme.toml always has.
        self.assertTrue(yazi.flavor_state(self.palette, "x",
                                          '[flavor]\ndark = "omarchy"\n')["flavor_selected"])
        light = dict(self.palette, mode="light")
        self.assertFalse(yazi.flavor_state(light, "x",
                                           '[flavor]\ndark = "omarchy"\n')["flavor_selected"])
        self.assertTrue(yazi.flavor_state(light, "x",
                                          '[flavor]\nlight = "omarchy"\n')["flavor_selected"])

    def test_a_file_that_selects_a_different_flavor_is_not_ours_to_claim(self):
        state = yazi.flavor_state(self.palette, "x", '[flavor]\ndark = "catppuccin-mocha"\n')
        self.assertFalse(state["flavor_selected"])

    def test_a_key_outside_the_flavor_section_selects_nothing(self):
        # yazi honours `dark` only inside `[flavor]`; a `dark` in another table must not answer for our
        # selection, or `status` disagrees with the action the same file implies.
        state = yazi.flavor_state(self.palette, "x", '[other]\ndark = "omarchy"\n')
        self.assertFalse(state["flavor_selected"])

    def test_a_file_that_selects_nothing_is_not_ours_either(self):
        self.assertFalse(yazi.flavor_state(self.palette, "x", '[mgr]\ncwd = {}\n')["flavor_selected"])


class SelectedFlavorCase(unittest.TestCase):
    """`selected_flavor`: the selection as read from the section yazi actually honours."""

    def test_a_value_inside_the_section_is_the_selection(self):
        self.assertEqual(yazi.selected_flavor('[flavor]\ndark = "omarchy"\n', ["dark"]), ["omarchy"])

    def test_a_value_outside_the_section_is_not(self):
        self.assertEqual(yazi.selected_flavor('[other]\ndark = "omarchy"\n', ["dark"]), [""])

    def test_a_byte_order_mark_section_is_still_the_selection(self):
        self.assertEqual(yazi.selected_flavor("\ufeff[flavor]\ndark = \"omarchy\"\n", ["dark"]),
                         ["omarchy"])

    def test_a_duplicated_flavor_header_uses_the_last_table(self):
        text = '[flavor]\ndark = "omarchy"\n[flavor]\ndark = "other"\n'
        self.assertEqual(yazi.selected_flavor(text, ["dark"]), ["other"])

    def test_no_section_selects_nothing(self):
        self.assertEqual(yazi.selected_flavor('cwd = {}\n', ["dark"]), [""])

    def test_the_section_ends_at_the_next_header(self):
        text = '[flavor]\ndark = "omarchy"\n\n[mgr]\ndark = "other"\n'
        self.assertEqual(yazi.selected_flavor(text, ["dark"]), ["omarchy"])


class LineValueCase(unittest.TestCase):
    def test_a_value_is_read_with_its_quotes_taken_off(self):
        self.assertEqual(yazi.line_value('dark = "omarchy"\n', "dark"), "omarchy")
        self.assertEqual(yazi.line_value("dark = 'omarchy'\n", "dark"), "omarchy")
        self.assertEqual(yazi.line_value("dark = omarchy\n", "dark"), "omarchy")

    def test_a_key_that_is_not_there_answers_nothing(self):
        self.assertIsNone(yazi.line_value('light = "omarchy"\n', "dark"))

    def test_a_commented_out_key_is_not_a_key(self):
        self.assertIsNone(yazi.line_value('# dark = "omarchy"\n', "dark"))

    def test_the_last_line_wins_when_a_key_is_repeated(self):
        # Same as a TOML parser: the later assignment is the one in effect, so that is the one to report.
        self.assertEqual(yazi.line_value('dark = "a"\ndark = "omarchy"\n', "dark"), "omarchy")


class ExitCodeCase(unittest.TestCase):
    def test_the_exit_codes_are_the_documented_contract(self):
        # Pinned literally: the installer, the hook and the tests all read these, and a plugin whose
        # "refused" was indistinguishable from "succeeded" would be a plugin that lies about what it did.
        # (Comparing against the constants alone cannot see a changed constant — it moves both sides.)
        self.assertEqual((yazi.EXIT_OK, yazi.EXIT_USAGE, yazi.EXIT_ENVIRONMENT, yazi.EXIT_REFUSED),
                         (0, 2, 3, 4))


class DesktopAnswerCase(unittest.TestCase):
    """The two questions this CLI asks the desktop, and the exact argv and flags it asks them with."""

    def setUp(self):
        self.calls = []
        self.stdout = {"yazi": "Yazi\n    Version: 26.9.1 (Arch Linux 2026-09-04)\n",
                       "xdg-mime": "yazi.desktop\n"}

        def fake_run(argv, **kwargs):
            self.calls.append((list(argv), kwargs))
            return mock.Mock(stdout=self.stdout.get(argv[0], ""))

        patcher = mock.patch("subprocess.run", fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)
        which = mock.patch("shutil.which", lambda name: f"/usr/bin/{name}")
        which.start()
        self.addCleanup(which.stop)

    def test_the_version_is_asked_for_with_the_flags_that_make_the_answer_readable(self):
        # `capture_output` and `text` are not decoration: without them `stdout` is None or bytes, every read
        # here answers "" and `status` would claim yazi is not installed while it is.
        self.assertEqual(yazi.yazi_version(), "26.9.1")
        argv, kwargs = self.calls[0]
        self.assertEqual(argv, ["yazi", "--version"])
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])

    def test_the_folder_handler_is_asked_about_the_directory_mime_type(self):
        self.assertEqual(yazi.directory_handler(), "yazi.desktop")
        argv, kwargs = self.calls[0]
        self.assertEqual(argv, ["xdg-mime", "query", "default", "inode/directory"])
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])

    def test_yazi_that_is_not_installed_is_answered_without_running_it(self):
        with mock.patch("shutil.which", lambda _name: ""):
            self.assertEqual(yazi.yazi_version(), "")

    def test_a_desktop_that_cannot_be_asked_answers_nothing_rather_than_raising(self):
        with mock.patch("subprocess.run", side_effect=OSError("no such command")):
            self.assertEqual(yazi.yazi_version(), "")
            self.assertEqual(yazi.directory_handler(), "")

    def test_a_version_line_that_is_not_there_answers_nothing(self):
        # A yazi that prints something else (a wrapper, a future version format) must not produce a version
        # string invented out of whatever follows the word "Version".
        self.stdout["yazi"] = "yazi, version something else\n"
        self.assertEqual(yazi.yazi_version(), "")


class SectionCase(unittest.TestCase):
    """What counts as a TOML section header, which decides where an edit stops."""

    def test_a_header_is_a_header(self):
        self.assertTrue(yazi.SECTION.match("[flavor]"))
        self.assertTrue(yazi.SECTION.match("[mgr]"))

    def test_a_comment_that_mentions_a_section_is_not_one(self):
        # A real theme file has comments; reading one as a header would end the section early and leave the
        # keys it was supposed to hold outside it.
        self.assertIsNone(yazi.SECTION.match("# [flavor]"))
        self.assertIsNone(yazi.SECTION.match("# see [mgr]"))

    def test_a_line_that_only_ends_with_a_bracket_is_not_one_either(self):
        # A multi-line array's closing `]`, which is exactly what a theme file with a rule list contains.
        self.assertIsNone(yazi.SECTION.match("]"))
        self.assertIsNone(yazi.SECTION.match("{ name = \"x\" },"))

    def test_a_value_that_contains_brackets_is_not_one(self):
        self.assertIsNone(yazi.SECTION.match('rules = [ "a", "b" ]'))

    def test_a_comment_inside_the_section_does_not_end_it(self):
        # The end-to-end consequence of the rule above: everything up to the next real header is ours to look
        # at, so a comment between the header and our key stays where the user put it.
        original = '[flavor]\n# [flavor] picks the flavor\nlight = ""\n\n[mgr]\ncwd = {}\n'
        text, action = yazi.select(original, ["dark"])
        self.assertEqual(action, "updated")
        self.assertEqual(text, '[flavor]\n# [flavor] picks the flavor\nlight = ""\ndark = "omarchy"\n\n'
                               '[mgr]\ncwd = {}\n')


class WriteIfChangedCase(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-unit-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def test_a_new_file_is_written(self):
        path = self.dir / "deep" / "flavor.toml"
        self.assertTrue(yazi.write_if_changed(path, "x = 1\n"))
        self.assertEqual(path.read_text(), "x = 1\n")

    def test_an_identical_file_is_not_touched(self):
        path = self.dir / "flavor.toml"
        path.write_text("x = 1\n")
        before = path.stat().st_mtime_ns
        self.assertFalse(yazi.write_if_changed(path, "x = 1\n"))
        self.assertEqual(path.stat().st_mtime_ns, before,
                         "a theme hook that rewrote an unchanged file would touch it on every theme set")

    def test_a_different_file_is_replaced(self):
        path = self.dir / "flavor.toml"
        path.write_text("x = 1\n")
        self.assertTrue(yazi.write_if_changed(path, "x = 2\n"))
        self.assertEqual(path.read_text(), "x = 2\n")

    def test_the_directories_it_needs_are_created_on_the_way(self):
        # The real path is `…/yazi/flavors/omarchy.yazi/flavor.toml` — two levels that do not exist on a
        # fresh account. A write that only handled a flat directory would leave the user unthemed and say
        # nothing about why.
        path = self.dir / "yazi" / "flavors" / "omarchy.yazi" / "flavor.toml"
        self.assertTrue(yazi.write_if_changed(path, "x = 1\n"))
        self.assertEqual(path.read_text(), "x = 1\n")


class DesktopEntrySearchCase(unittest.TestCase):
    """`desktop_entry_file`: the search order that decides which `yazi.desktop` the desktop uses."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-entry-"))
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))
        self.user = self.root / "user-share"
        self.system = self.root / "usr-share"

    def write_entry(self, base, body="[Desktop Entry]\n"):
        path = base / "applications" / "yazi.desktop"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        return path

    def test_the_user_s_directory_comes_first(self):
        # This is the whole mechanism: an entry earlier in this order is the one every caller gets.
        ours = self.write_entry(self.user, "# generated by omarchy-yazi\n[Desktop Entry]\n")
        self.write_entry(self.system, "[Desktop Entry]\nTerminal=true\n")
        self.assertEqual(yazi.desktop_entry_file(data_home=self.user, data_dirs=[str(self.system)]), ours)

    def test_without_a_user_entry_the_system_one_is_found(self):
        theirs = self.write_entry(self.system, "[Desktop Entry]\nTerminal=true\n")
        self.assertEqual(yazi.desktop_entry_file(data_home=self.user, data_dirs=[str(self.system)]), theirs)

    def test_an_empty_data_directory_in_the_list_is_skipped(self):
        # `$XDG_DATA_DIRS` is colon-separated and can contain empty fields; an empty field must not turn into
        # "applications/yazi.desktop" relative to the current directory.
        theirs = self.write_entry(self.system)
        self.assertEqual(yazi.desktop_entry_file(data_home=self.user,
                                                 data_dirs=["", str(self.system)]), theirs)

    def test_no_entry_anywhere_answers_nothing(self):
        self.assertIsNone(yazi.desktop_entry_file(data_home=self.user, data_dirs=[str(self.system)]))

    def test_the_default_search_is_the_desktop_s_own(self):
        # Without arguments it must look where the desktop looks: XDG_DATA_HOME, then XDG_DATA_DIRS.
        with mock.patch.dict("os.environ", {"XDG_DATA_HOME": str(self.user),
                                            "XDG_DATA_DIRS": str(self.system)}):
            theirs = self.write_entry(self.system)
            self.assertEqual(yazi.desktop_entry_file(), theirs)


class BusServiceFileCase(unittest.TestCase):
    """Where the activation file goes: the directory the session bus searches before the system's."""

    def test_it_lives_in_the_user_s_data_directory(self):
        home = pathlib.Path("/tmp/example-data")
        self.assertEqual(yazi.bus_service_file(data_home=home),
                         home / "dbus-1" / "services" / "org.freedesktop.FileManager1.service")

    def test_the_default_follows_xdg_data_home(self):
        with mock.patch.dict("os.environ", {"XDG_DATA_HOME": "/tmp/example-data"}):
            self.assertEqual(yazi.bus_service_file(),
                             pathlib.Path("/tmp/example-data/dbus-1/services/"
                                          "org.freedesktop.FileManager1.service"))

    def test_the_file_is_named_after_the_bus_name_the_applications_call(self):
        self.assertEqual(yazi.BUS_SERVICE_FILE, f"{yazi.FM1_BUS_NAME}.service")
        self.assertEqual(yazi.FM1_BUS_NAME, "org.freedesktop.FileManager1")


class ServiceUnitCase(unittest.TestCase):
    """Where the unit lives, and what systemd says about it."""

    def test_the_unit_lives_where_systemd_looks_for_user_units(self):
        config = pathlib.Path("/tmp/example-config")
        self.assertEqual(yazi.service_unit_file(config),
                         config / "systemd" / "user" / "omarchy-yazi-filemanager1.service")

    def test_the_state_is_systemd_s_own_word(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout="active\n")):
            self.assertEqual(yazi.service_unit_state(), "active")

    def test_a_unit_systemd_cannot_be_asked_about_answers_nothing(self):
        # `is-active` exits non-zero for an inactive unit, and there may be no user manager at all; `status`
        # reports either as "not running" rather than failing.
        for answer in (mock.Mock(returncode=3, stdout="inactive\n"), mock.Mock(returncode=1, stdout="")):
            with self.subTest(answer=answer):
                with mock.patch("subprocess.run", return_value=answer):
                    self.assertEqual(yazi.service_unit_state(), "")
        with mock.patch("subprocess.run", side_effect=OSError("no systemctl")):
            self.assertEqual(yazi.service_unit_state(), "")


class FileManagerOwnerCase(unittest.TestCase):
    """Who answers for the file-manager name, read from the bus rather than assumed."""

    def setUp(self):
        self.calls = []

        def fake_run(argv, **kwargs):
            self.calls.append(list(argv))
            answers = {
                "GetNameOwner": mock.Mock(returncode=0, stdout='s ":1.44"\n'),
                "GetConnectionUnixProcessID": mock.Mock(returncode=0, stdout="u 4242\n"),
            }
            for key, answer in answers.items():
                if key in argv:
                    return answer
            return mock.Mock(returncode=0, stdout="")

        patcher = mock.patch("subprocess.run", fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_owner_is_resolved_to_the_program_that_would_open_a_folder(self):
        with mock.patch("os.readlink", lambda path: "/usr/bin/nautilus"), \
                mock.patch("builtins.open", mock.mock_open(read_data=b"/usr/bin/nautilus\0--gapplication\0")):
            owner = yazi.file_manager_owner()
        self.assertEqual(owner["unique"], ":1.44")
        self.assertEqual(owner["exe"], "/usr/bin/nautilus")
        self.assertEqual(owner["command"], "/usr/bin/nautilus --gapplication")
        self.assertIn("GetNameOwner", " ".join(self.calls[0]))
        self.assertIn("GetConnectionUnixProcessID", " ".join(self.calls[1]))
        self.assertEqual(self.calls[1][-1], ":1.44", "the unique name is what the second call needs")

    def test_an_unowned_name_is_a_normal_state_not_an_error(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stdout="",
                                                                stderr="Call failed: no owner")):
            self.assertEqual(yazi.file_manager_owner(), {"unique": "", "exe": "", "command": ""})

    def test_a_bus_that_cannot_be_asked_answers_nothing(self):
        with mock.patch("subprocess.run", side_effect=OSError("no busctl")):
            self.assertEqual(yazi.file_manager_owner(), {"unique": "", "exe": "", "command": ""})

    def test_an_owner_whose_process_cannot_be_read_still_names_the_connection(self):
        # A process that exited between the two calls must not raise: `status` is the command a user runs
        # when something is wrong.
        with mock.patch("os.readlink", side_effect=OSError("gone")), \
                mock.patch("builtins.open", side_effect=OSError("gone")):
            self.assertEqual(yazi.file_manager_owner(),
                             {"unique": ":1.44", "exe": "", "command": ""})

    def test_a_pid_that_is_not_reported_answers_with_the_connection_only(self):
        def fake_run(argv, **kwargs):
            if "GetNameOwner" in argv:
                return mock.Mock(returncode=0, stdout='s ":1.44"\n')
            return mock.Mock(returncode=1, stdout="")

        with mock.patch("subprocess.run", fake_run):
            self.assertEqual(yazi.file_manager_owner(),
                             {"unique": ":1.44", "exe": "", "command": ""})

    def test_our_own_service_is_recognised_by_its_command_line_not_its_interpreter(self):
        # Ours is a Python script: its executable is the interpreter, so only the argument names it. Matching
        # on the executable would report our own service as somebody else's.
        with mock.patch("os.readlink", lambda path: "/usr/bin/python3.14"), \
                mock.patch("builtins.open",
                           mock.mock_open(read_data=b"/usr/bin/python3\0"
                                                    b"/opt/omarchy-yazi/omarchy-yazi-filemanager1\0")):
            details = yazi.process_details("4242")
        self.assertEqual(details["exe"], "/usr/bin/python3.14")
        self.assertIn(yazi.SERVICE_NAME, details["command"],
                      "the executable is an interpreter; only the command line names the service")


class PathCase(unittest.TestCase):
    def test_the_paths_follow_the_xdg_variables(self):
        # A test (or a user) pinning either variable must never have this write into the real home.
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/cfg", "XDG_STATE_HOME": "/tmp/st"}):
            self.assertEqual(yazi.config_home(), pathlib.Path("/tmp/cfg"))
            self.assertEqual(yazi.state_home(), pathlib.Path("/tmp/st"))
            self.assertEqual(yazi.flavor_path(), pathlib.Path("/tmp/cfg/yazi/flavors/omarchy.yazi/"
                                                              "flavor.toml"))
            self.assertEqual(yazi.theme_path(), pathlib.Path("/tmp/cfg/yazi/theme.toml"))
            self.assertEqual(yazi.palette_path(),
                             pathlib.Path("/tmp/st/omarchy/current/theme/colors.toml"))
            self.assertEqual(yazi.hypr_fragment(), pathlib.Path("/tmp/cfg/hypr/yazi-bindings.lua"))

    def test_the_theme_name_comes_from_the_link_omarchy_maintains(self):
        dir = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-theme-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(dir, ignore_errors=True))
        (dir / "themes" / "yellow-on-black").mkdir(parents=True)
        (dir / "omarchy" / "current").mkdir(parents=True)
        (dir / "omarchy" / "current" / "theme").symlink_to(dir / "themes" / "yellow-on-black")
        self.assertEqual(yazi.theme_name(dir), "yellow-on-black")

    def test_no_theme_applied_answers_nothing_rather_than_raising(self):
        dir = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-theme-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(dir, ignore_errors=True))
        self.assertEqual(yazi.theme_name(dir), "")

    def test_a_dangling_theme_link_answers_nothing_too(self):
        # A theme that was deleted while it was applied: `status` still has to report, not traceback.
        dir = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-theme-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(dir, ignore_errors=True))
        (dir / "omarchy" / "current").mkdir(parents=True)
        (dir / "omarchy" / "current" / "theme").symlink_to(dir / "themes" / "gone")
        self.assertEqual(yazi.theme_name(dir), "gone")


class FileDialogCase(unittest.TestCase):
    """The file-dialog route: what a `portals.conf` says, and which files decide "Open…"."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-dialog-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.config = self.tmp / "config"
        self.data = self.tmp / "data"

    def test_the_preference_is_read_from_the_preferred_section(self):
        text = ("[preferred]\ndefault=gtk\n"
                f"{yazi.PORTAL_IFACE}={yazi.PORTAL_BACKEND}\n")
        self.assertEqual(yazi.preferred_backend(text), yazi.PORTAL_BACKEND)

    def test_a_key_outside_the_preferred_section_is_not_a_preference(self):
        # `portals.conf` sections configure other things too; a key in one of them is not what the portal
        # reads for this interface, and reporting it as one would make `status` say "wired" when it is not.
        text = f"[other]\n{yazi.PORTAL_IFACE}={yazi.PORTAL_BACKEND}\n[preferred]\ndefault=gtk\n"
        self.assertEqual(yazi.preferred_backend(text), "")

    def test_a_commented_key_is_not_a_preference(self):
        # `;` and `#` both start a comment in this format, and an install that has been taken back out leaves
        # nothing but the header behind. A commented key still means "not chosen".
        for comment in (";", "#"):
            with self.subTest(comment=comment):
                text = f"[preferred]\n{comment} {yazi.PREFERRED_KEY}\n"
                self.assertEqual(yazi.preferred_backend(text), "")

    def test_the_last_key_wins(self):
        # A file naming the interface twice acts on the last line; `status` has to agree with what the
        # portal would do, not with the first line it happens to read.
        text = f"[preferred]\n{yazi.PREFERRED_KEY}\n{yazi.PORTAL_IFACE}=gtk\n"
        self.assertEqual(yazi.preferred_backend(text), "gtk")

    def test_whitespace_around_the_key_and_value_is_ignored(self):
        text = f"[preferred]\n  {yazi.PORTAL_IFACE} = {yazi.PORTAL_BACKEND}  \n"
        self.assertEqual(yazi.preferred_backend(text), yazi.PORTAL_BACKEND)

    def test_a_default_entry_alone_answers_nothing(self):
        # `default=gtk` is what an Omarchy machine already has; it says nothing about who answers a *file
        # dialog*, so it must not be reported as this plugin's preference.
        self.assertEqual(yazi.preferred_backend("[preferred]\ndefault=gtk\n"), "")

    def test_the_file_is_the_desktop_suffixed_one(self):
        # Measured: xdg-desktop-portal 1.22 reads `$XDG_CONFIG_HOME/xdg-desktop-portal/hyprland-portals.conf`
        # and only looks for the generic `portals.conf` in /etc/xdg, ~/.local/share and /usr/share. Writing
        # the documented name alone is silently ignored, so the name is pinned here.
        self.assertEqual(yazi.portals_conf_path(self.config),
                         self.config / "xdg-desktop-portal" / "hyprland-portals.conf")
        self.assertIn("hyprland", yazi.PORTALS_CONF_NAME)

    def test_the_backend_is_looked_for_in_the_documented_order(self):
        # The override wins, then a build of the user's own (nothing here needs root), then the system.
        found = self.tmp / "backend"
        found.write_text("")
        found.chmod(0o755)
        env = {"OMARCHY_YAZI_TERMFILECHOOSER": str(found)}
        self.assertEqual(yazi.termfilechooser_binary(env, home=self.tmp), str(found))

    def test_a_missing_backend_answers_nothing(self):
        self.assertEqual(yazi.termfilechooser_binary({}, home=self.tmp), "")

    def test_a_backend_that_is_not_executable_is_not_a_backend(self):
        not_executable = self.tmp / ".local" / "libexec" / yazi.TERMFILECHOOSER
        not_executable.parent.mkdir(parents=True)
        not_executable.write_text("")
        not_executable.chmod(0o644)
        self.assertEqual(yazi.termfilechooser_binary({}, home=self.tmp), "")

    def _write_tree(self, *, preference=None, fragment=True):
        conf = self.tmp / "config" / "xdg-desktop-portal" / "hyprland-portals.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text(preference if preference is not None
                        else f"[preferred]\n{yazi.PREFERRED_KEY}\n")
        plugin_config = self.config / yazi.TERMFILECHOOSER / "config"
        plugin_config.parent.mkdir(parents=True, exist_ok=True)
        plugin_config.write_text(f"{yazi.MARKER}\n[filechooser]\ncmd=yazi-wrapper.sh\n")
        portal = self.data / "xdg-desktop-portal" / "portals" / f"{yazi.PORTAL_BACKEND}.portal"
        portal.parent.mkdir(parents=True, exist_ok=True)
        portal.write_text(f"[portal]\nDBusName={yazi.PORTAL_BUS_NAME}\n")
        activation = self.data / "dbus-1" / "services" / f"{yazi.PORTAL_BUS_NAME}.service"
        activation.parent.mkdir(parents=True, exist_ok=True)
        activation.write_text(f"{yazi.MARKER}\n[D-BUS Service]\nName={yazi.PORTAL_BUS_NAME}\n")
        unit = self.config / "systemd" / "user" / f"{yazi.TERMFILECHOOSER}.service"
        unit.parent.mkdir(parents=True, exist_ok=True)
        unit.write_text(f"{yazi.MARKER}\n[Unit]\nDescription=Portal service\n")
        if not fragment:
            return
        fragment_path = self.config / "hypr" / "yazi-bindings.lua"
        fragment_path.parent.mkdir(parents=True, exist_ok=True)
        fragment_path.write_text('hl.env("GTK_USE_PORTAL", "1")\n')

    def test_a_complete_install_is_reported_as_wired(self):
        self._write_tree()
        state = yazi.file_dialog_state(self.config, self.data, binary="/tmp/backend",
                                       unit_state="active")
        self.assertTrue(state["backend_present"])
        self.assertEqual(state["named_backend"], yazi.PORTAL_BACKEND)
        self.assertTrue(state["portal_definition_present"])
        self.assertTrue(state["plugin_config_is_ours"])
        self.assertTrue(state["activation_file_is_ours"])
        self.assertTrue(state["service_unit_installed"])
        self.assertEqual(state["service_unit_state"], "active")
        self.assertTrue(state["gtk_use_portal"])

    def test_a_file_without_the_preference_is_reported_as_not_naming_a_backend(self):
        # The backend can be installed, running and defined — and still unused, because nothing names it.
        self._write_tree(preference="[preferred]\ndefault=gtk\n")
        state = yazi.file_dialog_state(self.config, self.data, binary="/tmp/backend", unit_state="active")
        self.assertEqual(state["named_backend"], "")
        self.assertTrue(state["backend_present"])

    def test_a_fragment_without_the_variable_is_reported(self):
        # GTK 3 applications would then never ask the portal, whatever the backend's state is.
        self._write_tree(fragment=False)
        state = yazi.file_dialog_state(self.config, self.data, binary="/tmp/backend", unit_state="active")
        self.assertFalse(state["gtk_use_portal"])

    def test_a_foreign_config_file_is_not_reported_as_ours(self):
        self._write_tree()
        (self.config / yazi.TERMFILECHOOSER / "config").write_text("[filechooser]\ncmd=lf\n")
        state = yazi.file_dialog_state(self.config, self.data, binary="/tmp/backend", unit_state="active")
        self.assertFalse(state["plugin_config_is_ours"])


if __name__ == "__main__":
    unittest.main()
