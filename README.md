# XFCE Dynamic Workspaces
This project aims to provide XFCE with dynamic workspaces similar to those found in the GNOME desktop environment. Use in conjunction with Xfdashboard and you got yourself a Gnome lite.

## Compatibility
This project has only been tested on XFCE, but it should work on other desktop environments as long as they are compatible with wnck and wmctrl. Special windows (desktop, panels, docks, menus, notifications, drop-down terminals...) are ignored automatically; if one still causes trouble, it can be added to the blacklist inside the script itself (see `Adding windows to the blacklist`). It will only work on X11 though as libwnck and wmctrl do not support wayland.

## Installation:
```bash
# Install the required dependencies:
# Ubuntu/Debian
sudo apt install python3-gi gir1.2-wnck-3.0 gir1.2-notify-0.7 wmctrl
# Fedora
sudo dnf install python3-gobject libwnck3 wmctrl

# Clone the repository:
git clone https://github.com/DimseBoms/XFCE-Dynamic-Workspace

# Usage
python3 ./XFCE-Dynamic-Workspace/dynamic_workspaces.py
```

## Options
- `--min N`: workspaces 1 to N always exist, even when they are empty (default: 1). Above N, workspaces are added and removed dynamically. The default can be changed in `DEFAULT_MINIMUM` at the top of the script. Note that the number of workspaces in Xfce's settings can't be used for this, because xfsettingsd overwrites it every time the number of workspaces changes.
- `--max N`: safety limit (default: 16). The script never adds an empty workspace beyond N, in case some special window is counted by mistake; it never removes workspaces that have windows, and if `--min` is higher, the minimum wins. When the limit is reached, a warning is printed. The default can be changed in `DEFAULT_MAXIMUM`.
- `--number-names` (Xfce only): name every workspace with its number (1, 2, 3...) up to the maximum, instead of the long default names ("Workspace N") that Xfce gives to new workspaces. Names go by position, so they stay right when a workspace in the middle is removed. It replaces any names set by hand, once at startup; to go back to the default names, stop using the option and run `xfconf-query -c xfwm4 -p /general/workspace_names -r`.
- `--no-notify`: don't show a notification when switching workspaces.
- `--debug`: print debugging information.

## Which windows count
Only windows that are of type normal or dialog and appear in the taskbar keep a workspace alive. Desktop, panels, docks, menus, toolbars, splash screens, notifications, drop-down terminals and other windows hidden from the taskbar are ignored, as are windows shown on all workspaces. This works the same in any language, because it doesn't depend on window titles.

## Adding windows to the blacklist
If workspaces seem to pile up, getting added one after another in a continuous loop, some special window is still being counted. Start the script manually with the `--debug` flag: it prints every window with its class, type, whether it is hidden from the taskbar, its workspace and whether it counts. Add the class of the culprit to `self.window_class_blacklist` inside the script. Entries are matched (case-insensitive) against the window class (`WM_CLASS`, shown by `xprop WM_CLASS` when you click a window) or against `instance.role` (e.g. `tilix.quake`).

## Add the script to autostart:
Add an autostart entry with the exec=
```
/path/to/python3 /path/to/script/dynamic_workspaces.py
```
