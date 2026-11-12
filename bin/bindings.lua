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
