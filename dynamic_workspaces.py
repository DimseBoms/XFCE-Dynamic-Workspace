#!/usr/bin/env python3

import gi
gi.require_version('Wnck', '3.0')
gi.require_version('Gtk', '3.0')
gi.require_version('Notify', '0.7')
from gi.repository import Wnck, Gtk, Notify, GLib
import signal
import os
import subprocess
import sys


# Default values, used when the options --min / --max are not given.
# DEFAULT_MINIMUM: workspaces 1..N always exist, even if empty.
# DEFAULT_MAXIMUM: safety limit, no empty workspaces are added beyond it.
DEFAULT_MINIMUM = 1
DEFAULT_MAXIMUM = 16


class DynamicWorkspaces:
    # Self initialization
    # minimum: workspaces 1..minimum always exist (--min).
    # maximum: safety limit, the script never adds workspaces beyond it, in
    # case some special window counts by mistake (--max). It never removes
    # occupied workspaces, and if the minimum is higher, the minimum wins.
    # number_names: name every workspace with its number (--number-names).
    # Note: the minimum can't be read from Settings > Workspaces, because
    # xfsettingsd overwrites that value with the current number of workspaces
    # every time it changes.
    def __init__(self, DEBUG=False, NOTIFY=True, MINIMUM=DEFAULT_MINIMUM,
                 MAXIMUM=DEFAULT_MAXIMUM, NUMBER_NAMES=False):
        self.DEBUG = DEBUG
        self.NOTIFY = NOTIFY
        self.number_names = NUMBER_NAMES
        self.minimum = max(MINIMUM, 1)
        self.maximum = max(MAXIMUM, self.minimum)
        self.warned_maximum = False
        # Programs whose windows never count, even if they look like normal
        # windows. Each entry is matched (case-insensitive) against the window
        # class (WM_CLASS, see it with "xprop WM_CLASS") or "instance.role".
        # Most special windows (desktop, panels, menus, notifications, drop-down
        # terminals) are already ignored by type, so this is usually enough.
        self.window_class_blacklist = [
            "tilix.quake"
        ]
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        self.screen = Wnck.Screen.get_default()
        if self.NOTIFY:
            self.popup = Notify.Notification.new("")
            self.popup.set_timeout(1)
            Notify.init("Workspace Switch Notifier")

    # Notification handling
    def update_notification(self, in_screen, in_previously_active_workspace):
        # Gets the current amount of workspaces
        try:
            workspace_num = str(
                self.screen.get_active_workspace().get_number() + 1)
        except:
            workspace_num = None
        if workspace_num:
            self.popup.update(f"Workspace {workspace_num}")
            try:
                # Try to activate, but in some cases (like screensaver), this can't be done.
                self.popup.show()
            except:
                pass

    # Main logic for handling of dynamic workspaces.
    # Workspaces 1..minimum are fixed: they are never removed, even if empty.
    # Above the minimum, workspaces behave like in GNOME: empty ones in the
    # middle are removed and there is always one empty workspace at the end.
    # It looks at the whole state each time, so it can be called from any signal.
    def handle_dynamic_workspace(self, *args):
        try:
            workspaces = self.screen.get_workspaces()
        except Exception:
            return
        if not workspaces:
            return
        count = len(workspaces)
        active = self.screen.get_active_workspace()
        active_index = active.get_number() if active else 0

        # Indexes of the workspaces that have at least one window that counts.
        # Windows on all workspaces have no workspace of their own (None).
        occupied = set()
        for window in self.counted_windows():
            workspace = window.get_workspace()
            if workspace is not None:
                occupied.add(workspace.get_number())
        highest = max(occupied) if occupied else -1

        # Remove one empty workspace between the fixed ones and the last
        # occupied one (never the active one). Only one per call: removing it fires "workspace-destroyed",
        # which calls this method again with fresh data.
        for index in range(self.minimum, highest):
            if index not in occupied and index != active_index:
                self.remove_workspace_by_index(index, active_index, count)
                return

        # Wanted number of workspaces: at least the minimum, never fewer than
        # needed to keep the occupied and the active ones, plus one empty after
        # the last occupied one unless that goes over the maximum (a safety
        # limit in case some special window counts by mistake).
        wanted = max(self.minimum, highest + 1, active_index + 1,
                     min(highest + 2, self.maximum))
        # Warn once each time the limit is reached
        if highest + 2 > self.maximum:
            if not self.warned_maximum:
                print(f"Reached the maximum of {self.maximum} workspaces: no empty "
                      "workspace is added at the end. If you didn't fill them "
                      "yourself, run with --debug to find the window that counts "
                      "by mistake.", file=sys.stderr, flush=True)
                self.warned_maximum = True
        else:
            self.warned_maximum = False
        if wanted != count:
            self.set_workspace_count(wanted)

    # Window types that are "real" windows. The rest (desktop, docks/panels,
    # menus, toolbars, utilities, splash screens) never count.
    COUNTED_TYPES = (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG)

    # Decides whether a window keeps its workspace alive. Windows on all
    # workspaces are not checked here: they have no workspace of their own
    # (get_workspace() returns None) and handle_dynamic_workspace skips them.
    def counts(self, window):
        if window.get_window_type() not in self.COUNTED_TYPES:
            return False
        # Windows hidden from the taskbar (notifications, drop-down terminals,
        # desktop widgets...) are not "work" windows
        if window.is_skip_tasklist():
            return False
        names = {window.get_class_group_name() or "", window.get_class_instance_name() or ""}
        if window.get_role():
            names.add(f"{window.get_class_instance_name()}.{window.get_role()}")
        blacklist = {entry.lower() for entry in self.window_class_blacklist}
        return not any(name.lower() in blacklist for name in names if name)

    # Returns the windows that count. In debug mode, prints every window with
    # the data used to decide, to find what to add to the blacklist.
    def counted_windows(self):
        result = []
        for window in self.screen.get_windows():
            counted = self.counts(window)
            if counted:
                result.append(window)
            if self.DEBUG:
                workspace = window.get_workspace()
                print(f"{'COUNTS ' if counted else 'ignored'} "
                      f"class={window.get_class_group_name()} "
                      f"instance={window.get_class_instance_name()} "
                      f"type={window.get_window_type().value_nick} "
                      f"skip_tasklist={window.is_skip_tasklist()} "
                      f"workspace={workspace.get_number() + 1 if workspace else 'all'} "
                      f"title={window.get_name()!r}", flush=True)
        if self.DEBUG:
            print("---", flush=True)
        return result

    # Changes the number of workspaces with wmctrl. Workspaces removed from the
    # end must be empty (handle_dynamic_workspace makes sure of that).
    def set_workspace_count(self, count):
        os.system(f"wmctrl -n {count}")

    # Removes the (empty) workspace at "index": moves every window on a later
    # workspace one place to the left, then drops the last workspace.
    def remove_workspace_by_index(self, index, active_index, count):
        for window in self.screen.get_windows():
            workspace = window.get_workspace()
            if workspace is not None and workspace.get_number() > index:
                window.move_to_workspace(
                    self.screen.get_workspaces()[workspace.get_number() - 1])
        self.set_workspace_count(count - 1)
        # If the active workspace was moved left, follow it so the user stays
        # with the same windows
        if active_index > index:
            os.system(f"wmctrl -s {active_index - 1}")

    # Names every workspace with its number ("1", "2", "3"...), up to the
    # maximum. Xfce only: xfsettingsd takes the names from this xfconf list,
    # and gives long default names ("Workspace N") to workspaces beyond the end
    # of the list. Names go by position, so they stay right when a workspace
    # in the middle is removed. It replaces any names set by hand.
    def apply_number_names(self):
        count = max(self.maximum, len(self.screen.get_workspaces()))
        command = ["xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_names",
                   "-n", "-a"]
        for number in range(1, count + 1):
            command += ["-t", "string", "-s", str(number)]
        try:
            subprocess.run(command, check=True)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"Could not set the workspace names with xfconf-query: {error}",
                  file=sys.stderr, flush=True)

    # Several events usually arrive together (e.g. moving a window, and our own
    # changes fire more). Instead of handling each one, wait until they stop
    # for a moment and handle them all at once.
    def schedule_update(self, *args):
        if not self.update_pending:
            self.update_pending = True
            GLib.timeout_add(100, self.run_scheduled_update)

    def run_scheduled_update(self):
        self.update_pending = False
        self.handle_dynamic_workspace()
        return False  # run only once

    # Listens to changes in a window that decide whether it counts: being sent
    # to another workspace, put on all workspaces or hidden from the taskbar
    # (state), or changing its type or class. The screen has no signal for these, so each window is
    # connected on its own.
    def watch_window(self, window):
        for signal_name in ("workspace-changed", "state-changed", "type-changed", "class-changed"):
            window.connect(signal_name, self.schedule_update)

    def on_window_opened(self, in_screen, window):
        self.watch_window(window)
        self.schedule_update()

    # Assigns functions to Wnck.Screen signals. Check out the API docs at
    # "http://lazka.github.io/pgi-docs/index.html#Wnck-3.0/classes/Screen.html"
    def connect_signals(self):
        self.update_pending = False
        # Adjust the workspaces once at startup, keeping the windows where they
        # are. It runs from the main loop, once wnck has read everything.
        self.screen.force_update()
        if self.number_names:
            self.apply_number_names()
        for window in self.screen.get_windows():
            self.watch_window(window)
        self.schedule_update()
        if self.NOTIFY:
            self.screen.connect("active-workspace-changed", self.update_notification)
        self.screen.connect("active-workspace-changed", self.schedule_update)
        self.screen.connect("workspace-created", self.schedule_update)
        self.screen.connect("workspace-destroyed", self.schedule_update)
        self.screen.connect("window-opened", self.on_window_opened)
        self.screen.connect("window-closed", self.schedule_update)
        Gtk.main()


# Reads a numeric option given as "--min 3" or "--min=3"
def read_number_option(name, default):
    args = sys.argv[1:]
    for i, arg in enumerate(args):
        value = None
        if arg == name and i + 1 < len(args):
            value = args[i + 1]
        elif arg.startswith(name + "="):
            value = arg.split("=", 1)[1]
        if value is not None:
            try:
                return int(value)
            except ValueError:
                sys.exit(f"{name} needs a whole number, got {value!r}")
    return default


# Starts the program
if __name__ == '__main__':
    DEBUG = False
    NOTIFY = True
    NUMBER_NAMES = False
    for arg in sys.argv:
        if arg == "--debug":
            print("Debug mode enabled")
            DEBUG = True
        elif arg == "--no-notify":
            print("Notifications disabled")
            NOTIFY = False
        elif arg == "--number-names":
            print("Workspaces will be named with their number")
            NUMBER_NAMES = True
    MINIMUM = read_number_option("--min", DEFAULT_MINIMUM)
    MAXIMUM = read_number_option("--max", DEFAULT_MAXIMUM)
    print("Started workspace indicator")
    workspace_handler = DynamicWorkspaces(DEBUG, NOTIFY, MINIMUM, MAXIMUM, NUMBER_NAMES)
    print(f"Workspaces: minimum {workspace_handler.minimum}, "
          f"maximum {workspace_handler.maximum}", flush=True)
    workspace_handler.connect_signals()
