-- omarchy-yazi: the file-manager keys, pointed at yazi instead of the preinstalled Files app.
--
-- Copied into ~/.config/hypr/yazi-bindings.lua by install.sh, which also adds
-- `require("hypr.yazi-bindings")` to hyprland.lua — so this file never has to know where the checkout
-- lives (the launcher it names is on PATH by name, not by path).
--
-- `o.rebind`, not `o.bind`: both keys are already taken by Omarchy's own bindings, and rebinding removes
-- the existing binding before adding the replacement. Two bindings on one key would both fire, and which
-- one wins would be registration order — i.e. luck, on a key whose whole job is to open one thing.
--
-- The `{ omarchy = "..." }` values become `omarchy-launch-<value>`, so these resolve to this plugin's
-- launcher: `omarchy-launch-yazi` and `omarchy-launch-yazi --cwd`. The labels are kept identical to
-- Omarchy's own ("File manager" / "File manager (cwd)") on purpose: the keybinding menu is generated from
-- this description, and the user asked for the file manager, not for a second entry beside it.

o.rebind("SUPER + SHIFT + F", "File manager", { omarchy = "yazi" })
o.rebind("SUPER + ALT + SHIFT + F", "File manager (cwd)", { omarchy = "yazi --cwd" })

-- The two halves of the file-dialog route that have nowhere else to live, kept here because this fragment
-- is the one Hyprland file install.sh owns.
--
-- GTK_USE_PORTAL: an application's "Open…" only reaches xdg-desktop-portal (and so the terminal file
-- chooser) if it asks the portal. GTK 4 asks; GTK 3 applications — Thunderbird, most of the older desktop
-- — draw their own dialog unless this is set. It is set for the whole session rather than per application
-- because the alternative is a list of applications, and the list is always out of date.
--
-- The float rule: the chooser runs yazi in a terminal started with `--app-id=yazi-chooser`, so this tag
-- matches exactly the dialog window. Yazi opened by keybinding keeps Omarchy's terminal treatment and
-- stays tiled; `floating-window` is Omarchy's own tag (float, centre, 875x600), not a size invented here.
hl.env("GTK_USE_PORTAL", "1")
o.window({ class = "^yazi-chooser$" }, { tag = "+floating-window" })
