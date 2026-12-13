"""Zeta installer: archinstall-style TUI for the tty, strictly black and white.

Layout: title bar, grouped menu on the left, Info panel on the right,
key bar at the bottom. Every answer is picked from a list or typed in a
small dialog; nothing touches the disk until Install is confirmed.
"""
import os
import shutil
import subprocess
import sys
import threading

from textual.app import App, ComposeResult
from textual.containers import Center, Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Label, ListItem, ListView, OptionList, RichLog, Static
from textual.widgets.option_list import Option

from . import __version__, gpu, install, kernel_repo, logo
from .config import (DEFAULTS, DESKTOPS, DISPLAY_MANAGERS, KERNELS, KEYMAPS, LANGUAGES, THEMES,
                     TIMEZONES, colors)


def lsblk(kind: str) -> list:
    """[(device, description)] for whole disks ("disk") or partitions ("part")."""
    try:
        # Loop devices (7) and optical drives (11) are left out by number; zram has no fixed
        # number (virtio disks can get the one it had), so it is left out by name.
        out = subprocess.run(["lsblk", "-rnpo", "NAME,TYPE,SIZE,FSTYPE,LABEL", "-e", "7,11"],
                             capture_output=True, text=True).stdout
    except OSError:
        return []
    rows = [line.split(" ") for line in out.splitlines() if line.strip() and not line.startswith("/dev/zram")]
    return [(r[0], " ".join(x for x in [r[0]] + r[2:] if x)) for r in rows if len(r) > 1 and r[1] == kind]


def questions() -> list:
    """The 19 questions, in groups: [[(key, label, kind, choices, help), ...], ...].

    kind is "choice" (pick from a list) or "text" (type it).
    """
    return [
        [("network", "Internet connection", "choice",
          [("auto", "Automatic (wired, DHCP)"), ("wifi", "Wi-Fi (opens nmtui)")],
          "Everything is downloaded with dnf during the install,\nso a working connection is required.")],
        [("keymap", "Keyboard layout", "choice", [(k, v[0]) for k, v in KEYMAPS.items()],
          "Used on the console and in graphical sessions."),
         ("language", "Language", "choice", [(k, f"{v[0]} - {k}") for k, v in LANGUAGES.items()],
          "System locale. The matching language pack is installed."),
         ("timezone", "Timezone", "choice", [(x, x) for x in TIMEZONES], "")],
        [("disk", "Target disk", "choice", lsblk("disk"),
          "With automatic partitioning, the whole disk is erased."),
         ("partitioning", "Partitioning", "choice",
          [("auto", "Automatic (erases the whole disk)"), ("manual", "Manual (opens cfdisk)")],
          "Manual: create the partitions in cfdisk, then say which\nis EFI, /boot and root. An existing EFI partition is kept."),
         ("filesystem", "Filesystem", "choice", [("btrfs", "Btrfs + snapshots (snapper)"), ("ext4", "ext4")], ""),
         ("swap", "Swap", "choice", [("zram", "zram (compressed memory)"), ("file", "4 GB swap file"), ("none", "None")], ""),
         ("bootloader", "Bootloader", "choice", [("grub", "GRUB"), ("systemd-boot", "systemd-boot (experimental)")], "")],
        [("kernel", "Kernel", "choice", [(k, v[0]) for k, v in KERNELS.items()],
          "Zeta: the CachyOS kernel, signed for Secure Boot; needs a CPU\nfrom 2013 or later (x86-64-v3). COPR kernels are not signed:\nSecure Boot must be off."),
         ("repos", "Extra repositories", "choice",
          [("both", "RPM Fusion + Flatpak (Flathub)"), ("rpmfusion", "RPM Fusion only"),
           ("flatpak", "Flatpak only"), ("none", "None")], ""),
         ("extra_packages", "Extra packages", "text", None, "dnf package names separated by spaces.")],
        [("hostname", "Hostname", "text", None, ""),
         ("username", "User account", "text", None, "The user name, then its password (asked twice)."),
         ("root_mode", "Administrator rights", "choice",
          [("sudo", "sudo, root account locked"), ("both", "sudo + root (same password)"),
           ("root", "root only, no sudo")], "")],
        [("desktop", "Desktop", "choice", [(k, v[0]) for k, v in DESKTOPS.items()],
          "Not on the ISO: downloaded and installed with dnf."),
         ("display_manager", "Login screen", "choice", [(k, v[0]) for k, v in DISPLAY_MANAGERS.items()], "")],
        [("logo", "ASCII logo", "choice", list(logo.VARIANTS.items()), "Shown here, in fastfetch and on the login tty."),
         ("theme", "Colours", "choice", [(k, v[0]) for k, v in THEMES.items()],
          "Black and white only. Also used for the boot screens.")],
    ]


class Progress(Static):
    """Progress bar made of plain ASCII, so any console font can draw it."""

    def __init__(self, width=48, percent=True, **kw):
        super().__init__(**kw)
        self.bar_width, self.percent = width, percent

    def on_mount(self):
        self.set(0, 1)

    def set(self, done, total):
        inner = self.bar_width - 2
        filled = inner * done // max(total, 1)
        text = "[" + "=" * filled + " " * (inner - filled) + "]"
        self.update(text + (f" {100 * done // max(total, 1):>3}%" if self.percent else ""))


def title_bar(app) -> Static:
    mode = "   DRY RUN: no disk will be changed" if app.dry_run else ""
    return Static(f"{app.cfg['distro_name']} installer {__version__}{mode}", classes="bar")


FILTER_FROM = 20


class Ask(ModalScreen):
    """One question: a list to pick from, or a text field. preview(key) -> text is shown beside a list."""
    BINDINGS = [("escape", "cancel", "Back")]

    def __init__(self, label, kind, choices=None, current="", hint="", preview=None):
        super().__init__()
        self.label, self.kind, self.choices = label, kind, choices or []
        self.current, self.hint, self.preview = current, hint, preview
        # a long list (languages, keyboard layouts, timezones) gets a filter field above it
        self.filtered = kind == "choice" and len(self.choices) > FILTER_FROM

    def compose(self) -> ComposeResult:
        yield title_bar(self.app)
        with Center(id="middle"):
            with Vertical(id="dialog"):
                yield Label(self.label, id="q")
                if self.hint:
                    yield Label(self.hint, id="hint")
                if self.kind == "choice":
                    if self.filtered:
                        yield Input(placeholder="Type to filter", id="filter")
                    yield OptionList(*[Option(text, id=key) for key, text in self.choices])
                    if self.preview:
                        yield Static("", id="preview")
                else:
                    yield Input(value="" if self.kind == "password" else str(self.current),
                                password=self.kind == "password")
        keys = "Type to filter   Up/Down move" if self.filtered else "Up/Down move"
        yield Static(f"{keys}   Enter select   Esc back", classes="bar")

    def on_mount(self):
        self.query_one("#dialog").border_title = "Select" if self.kind == "choice" else "Type"
        if self.kind == "choice":
            keys = [k for k, _ in self.choices]
            self.query_one(OptionList).highlighted = keys.index(self.current) if self.current in keys else 0
            if self.filtered:
                self.query_one("#filter", Input).focus()

    def on_input_changed(self, event):
        if event.input.id != "filter":
            return
        words = event.value.lower().split()
        ol = self.query_one(OptionList)
        ol.clear_options()
        ol.add_options([Option(text, id=key) for key, text in self.choices
                        if all(w in f"{text} {key}".lower() for w in words)])
        if ol.option_count:
            ol.highlighted = 0

    def on_key(self, event):
        # Up/Down move in the list while the cursor stays in the filter field
        if self.filtered and event.key in ("up", "down", "pageup", "pagedown") and self.focused is not None \
                and self.focused.id == "filter":
            ol = self.query_one(OptionList)
            {"up": ol.action_cursor_up, "down": ol.action_cursor_down,
             "pageup": ol.action_page_up, "pagedown": ol.action_page_down}[event.key]()
            event.stop()

    def on_option_list_option_highlighted(self, event):
        if self.preview:
            self.query_one("#preview", Static).update(self.preview(event.option.id))

    def on_option_list_option_selected(self, event):
        self.dismiss(event.option.id)

    def on_input_submitted(self, event):
        if event.input.id == "filter":
            ol = self.query_one(OptionList)
            if ol.highlighted is not None:
                self.dismiss(ol.get_option_at_index(ol.highlighted).id)
            return
        self.dismiss(event.value)

    def action_cancel(self):
        self.dismiss(None)


class Splash(Screen):
    """The logo is revealed line by line, then the menu opens."""

    def compose(self) -> ComposeResult:
        cfg = self.app.cfg
        self.frames = logo.frames(cfg["logo"], cfg["distro_name"])
        with Vertical(id="splash"):
            yield Static(self.frames[0], id="logo")
            yield Progress(len(self.frames[0].split("\n")[0]) + 2, percent=False, id="progress")

    def on_mount(self):
        self.i = 0
        self.set_interval(0.08, self.tick)

    def tick(self):
        if self.i < len(self.frames):
            self.query_one("#logo", Static).update(self.frames[self.i])
            self.query_one("#progress", Progress).set(self.i + 1, len(self.frames))
        elif self.i == len(self.frames) + 6:
            self.app.switch_screen(Menu())
        self.i += 1


class Menu(Screen):
    BINDINGS = [("i", "install", "Install"), ("slash", "search", "Search"), ("q", "app.quit", "Quit")]

    def compose(self) -> ComposeResult:
        yield title_bar(self.app)
        yield Static("", id="heading")
        with Horizontal(id="body"):
            yield ListView(id="menu")
            with Vertical(id="info"):
                yield Static("", id="info-text")
                yield Static("", id="info-logo")
        yield Static("Up/Down move   Enter select   / search   i install   q quit", classes="bar")

    def on_mount(self):
        self.query_one("#info").border_title = "Info"
        lv = self.query_one("#menu", ListView)
        for group in self.app.groups:
            for n, (key, *_rest) in enumerate(group):
                lv.append(ListItem(Label("", id=f"row-{key}"), name=key, classes="gap" if n == 0 else ""))
        lv.append(ListItem(Label("", id="row-__install__"), name="__install__", classes="gap"))
        lv.append(ListItem(Label("", id="row-__quit__"), name="__quit__"))
        lv.index = 0
        self.call_after_refresh(self.refresh_menu)

    def on_resize(self, event):
        if self.query("#menu Label"):
            self.refresh_menu()

    def current(self) -> str:
        item = self.query_one("#menu", ListView).highlighted_child
        return item.name if item else ""

    def value(self, key) -> str:
        """The current answer to one question, as shown to the person."""
        cfg = self.app.cfg
        _, _, kind, choices, _ = self.app.q[key]
        v = cfg[key]
        if key == "username":
            return f"{v} (password set)" if v and cfg["password"] else "not set"
        if key == "disk" and cfg["partitioning"] == "manual":
            return "(manual partitioning)"
        if key == "partitioning" and v == "manual":
            lay = install.layout(cfg)
            return "manual: " + ", ".join(f"{k} {p or '?'}" for k, p in lay.items()
                                           if k != "boot" or cfg["bootloader"] == "grub")
        if kind == "choice":
            return dict(choices).get(v, v or "not chosen")
        return v or "-"

    def refresh_menu(self):
        """Rewrite the heading, every row and the Info panel from the current answers."""
        cfg, here = self.app.cfg, self.current()
        self.query_one("#heading", Static).update(
            f"[b]Set up your {cfg['distro_name']} installation[/b]\nConfigure each entry, then choose Install.")
        rows = [(k, q[1]) for k, q in self.app.q.items()] + [("__install__", "Install"), ("__quit__", "Quit")]
        for key, label in rows:
            self.query_one(f"#row-{key}", Label).update(("> " if key == here else "  ") + label)
        self.query_one("#info-text", Static).update(self.info(here))
        # The logo sits at the bottom of the Info panel when the panel is big enough for it.
        art = logo.render(cfg["logo"], cfg["distro_name"])
        panel = self.query_one("#info").size
        text_rows = self.info(here).count("\n") + 1
        fits = panel.height >= text_rows + art.count("\n") + 3 and panel.width >= len(art.split("\n")[0]) + 2
        self.query_one("#info-logo", Static).update(art if fits and here != "logo" else "")

    def info(self, key) -> str:
        cfg = self.app.cfg
        if key == "__quit__":
            return "Leave the installer without changing anything."
        if key == "__install__":
            lines = [f"{q[1]}: {self.value(k)}" for k, q in self.app.q.items()]
            errs = install.validate(cfg)
            return "\n".join(lines + [""] + (["Still missing:"] + [f"  - {e}" for e in errs] if errs else ["Ready to install."]))
        if key not in self.app.q:
            return ""
        _, label, _, _, help_text = self.app.q[key]
        text = f"{label}: {self.value(key)}"
        if key == "logo":
            text += "\n\n" + logo.render(cfg["logo"], cfg["distro_name"])
        return text + ("\n\n" + help_text if help_text else "")

    def on_list_view_highlighted(self, event):
        if self.query("#menu Label"):
            self.refresh_menu()

    def on_list_view_selected(self, event):
        key = event.item.name
        if key == "__install__":
            return self.action_install()
        if key == "__quit__":
            return self.app.exit()
        self.ask(key)

    def ask(self, key):
        app, cfg = self.app, self.app.cfg
        _, label, kind, choices, help_text = app.q[key]
        if key == "disk":
            choices = lsblk("disk")
            if not choices:
                return app.notify("No disk detected", severity="error")
        preview = (lambda k: logo.render(k, cfg["distro_name"])) if key == "logo" else None

        def done(value):
            if value is None:
                return
            cfg[key] = value.strip() if kind == "text" else value
            if key == "username":
                app.push_screen(Ask("Password", "password"), set_password)
            elif key == "network" and value == "wifi":
                app.run_tool(["nmtui"])
            elif key == "partitioning" and value == "manual":
                self.manual_partitions()
            elif key == "theme":
                app.refresh_css()
            self.refresh_menu()

        def set_password(value):
            if value:
                app.push_screen(Ask("Confirm the password", "password"), lambda again: confirm(value, again))

        def confirm(first, again):
            if first == again:
                cfg["password"] = first
            else:
                app.notify("The two passwords are different", severity="error")
            self.refresh_menu()

        app.push_screen(Ask(label, kind, choices, cfg[key], help_text, preview), done)

    def manual_partitions(self):
        """cfdisk on the chosen disk, then pick which partition is which."""
        app, cfg = self.app, self.app.cfg
        if cfg["disk"]:
            app.run_tool(["cfdisk", cfg["disk"]])
        parts = lsblk("part")
        if not parts:
            cfg["partitioning"] = "auto"
            return app.notify("No partition found: choose a disk first, then create the partitions",
                              severity="error")
        roles = [("part_efi", "EFI partition (kept if already FAT)"), ("part_root", "Root partition (will be formatted)")]
        if cfg["bootloader"] == "grub":
            roles.insert(1, ("part_boot", "/boot partition (will be formatted as ext4)"))

        def next_role(i):
            if i == len(roles):
                return self.refresh_menu()
            key, label = roles[i]

            def done(value):
                if value:
                    cfg[key] = value
                next_role(i + 1)
            app.push_screen(Ask(label, "choice", parts, cfg[key]), done)
        next_role(0)

    def action_search(self):
        def done(text):
            if not text:
                return
            lv = self.query_one("#menu", ListView)
            for n, item in enumerate(lv.children):
                label = self.app.q[item.name][1] if item.name in self.app.q else item.name.strip("_")
                if text.lower() in label.lower():
                    lv.index = n
                    return
            self.app.notify(f"No entry matches \"{text}\"", severity="warning")
        self.app.push_screen(Ask("Search the menu", "text"), done)

    def action_install(self):
        cfg = self.app.cfg
        errs = install.validate(cfg)
        if errs:
            return self.app.notify("\n".join(errs), title="Some answers are missing", severity="error", timeout=8)
        lay = install.layout(cfg)
        target = cfg["disk"] if cfg["partitioning"] == "auto" else ", ".join(p for p in (lay["boot"], lay["root"]) if p)
        warn = "Dry run: nothing will be changed." if self.app.dry_run else "This cannot be undone."

        def done(value):
            if value == "yes":
                self.app.push_screen(Run())
        self.app.push_screen(Ask(f"Erase {target} and install {cfg['distro_name']}?", "choice",
                                 [("no", "No, back to the menu"), ("yes", "Yes, install")], "no", warn), done)


def mok_notice(cfg) -> str:
    """What to do at the first boot when a Secure Boot key waits for enrolment."""
    if not cfg.get("secure_boot"):
        return ""
    steps = f"Choose Enroll MOK, Continue, Yes, then type this password: {cfg['mok_password']}\n"
    if cfg.get("kernel") == "zeta":
        return ("Secure Boot: at the next boot a blue MokManager screen asks to enrol the Zeta key.\n" + steps +
                "The computer then starts on the Fedora kernel, which makes the Zeta kernel the default:\n"
                "restart once more and the Zeta kernel runs from then on.")
    if install.akmod_mok(cfg):
        return ("Secure Boot: at the next boot a blue MokManager screen asks to enrol the key of the NVIDIA driver.\n"
                + steps + "The NVIDIA driver loads once the key is enrolled.")
    return ""


def nvidia_notice(cfg) -> str:
    """What the last screen says about the NVIDIA driver, when it was not the plain install."""
    kernel = cfg.get("kernel") or "fedora"
    rpmfusion = cfg.get("repos") in ("both", "rpmfusion")
    if cfg.get("nvidia_unread"):
        later = (f"zeta kernel {kernel} installs the driver later" if rpmfusion
                 else f"enable RPM Fusion, then zeta kernel {kernel} installs the driver")
        return f"NVIDIA driver not checked: the PCI devices could not be read. With an NVIDIA GPU, {later}."
    if cfg.get("nvidia") is None:
        if cfg.get("nvidia_seen"):
            # an id in neither list may be older than the drivers or newer than the lists: no telling which
            return "NVIDIA GPU not known to this Zeta version: the open-source driver (nouveau) is used."
        return ""
    if not rpmfusion:
        return "NVIDIA driver not installed: RPM Fusion was not selected. Enable it later to get the driver."
    if cfg.get("nvidia_later"):
        return ("NVIDIA driver not installed yet: RPM Fusion no longer has the version the Zeta kernel's module\n"
                "is built for. zeta update installs it once Zeta's kernel modules catch up.")
    return ""


class Run(Screen):
    BINDINGS = [("r", "reboot", "Reboot"), ("q", "app.quit", "Quit"), ("escape", "back", "Menu")]

    def compose(self) -> ComposeResult:
        yield title_bar(self.app)
        yield Progress(76, id="progress")
        with Center(id="logbox"):
            yield RichLog(id="log", wrap=True, markup=False, highlight=False)
        yield Static("Installing...", id="keys", classes="bar")

    def on_mount(self):
        self.finished = False
        self.query_one("#log").border_title = "Log"
        log, bar, app = self.query_one(RichLog), self.query_one(Progress), self.app

        def work():
            ok = True
            try:
                install.run(dict(app.cfg), lambda m: app.call_from_thread(log.write, m),
                            lambda a, b: app.call_from_thread(bar.set, a, b), app.dry_run)
            except Exception as ex:
                ok = False
                app.call_from_thread(log.write, f"ERROR: {ex}")
            app.call_from_thread(self.end, ok)
        threading.Thread(target=work, daemon=True).start()

    def end(self, ok):
        self.finished = True
        text = "Esc back to the menu   q quit"
        if ok and not self.app.dry_run:
            text = "r reboot   q quit"
        self.app.cfg["nvidia_later"] = ok and not self.app.dry_run and install.nvidia_deferred()
        notice = "\n".join(n for n in (mok_notice(self.app.cfg), nvidia_notice(self.app.cfg)) if n)
        if ok and notice:
            log = self.query_one(RichLog)
            log.write("")
            for line in notice.splitlines():
                log.write(line)
        self.query_one("#keys", Static).update(text)

    def action_back(self):
        if self.finished:
            self.app.pop_screen()

    def action_reboot(self):
        if self.finished and not self.app.dry_run:
            subprocess.run(["systemctl", "reboot"])


# Two colours only: $fg and $bg. No greys, no tints, no dimming.
CSS = """
* {
    scrollbar-color: $fg; scrollbar-color-hover: $fg; scrollbar-color-active: $fg;
    scrollbar-background: $bg; scrollbar-background-hover: $bg; scrollbar-background-active: $bg;
    scrollbar-corner-color: $bg; scrollbar-size-vertical: 1;
    background-tint: $bg 0%;
}
Screen { background: $bg; color: $fg; }
ModalScreen { background: $bg; }
.bar { width: 100%; height: 1; background: $fg; color: $bg; text-style: bold; content-align-horizontal: center; }
#heading { height: 2; margin: 1 2 0 2; }
#body { height: 1fr; margin: 0 1; }
#menu { width: 28; height: 100%; background: $bg; padding: 0 1 0 0; }
ListItem { background: $bg; color: $fg; }
ListItem.gap { margin-top: 1; }
ListItem Label { color: $fg; width: 100%; }
ListView > ListItem.-highlight, ListView:focus > ListItem.-highlight { background: $fg; color: $bg; text-style: bold; }
ListView > ListItem.-highlight Label, ListView:focus > ListItem.-highlight Label { color: $bg; }
#info { width: 1fr; height: 100%; border: solid $fg; border-title-color: $fg; border-title-background: $bg; padding: 0 1; }
#info-text { height: auto; }
#info-logo { width: 100%; height: 1fr; content-align: center bottom; }
#splash { align: center middle; height: 100%; }
#logo, #progress { width: 100%; height: auto; content-align-horizontal: center; }
#splash #progress { margin-top: 1; }
Run #progress { margin: 1 0; }
#middle { height: 1fr; align: center middle; }
#dialog { width: 64; height: auto; max-height: 100%; border: solid $fg; border-title-color: $fg;
          border-title-background: $bg; background: $bg; padding: 1 2; }
#dialog #q { width: 100%; text-style: bold; }
#dialog #hint { width: 100%; margin-top: 1; }
#preview { width: 100%; height: auto; margin-top: 1; content-align-horizontal: center; }
OptionList, OptionList:focus { background: $bg; color: $fg; border: none; height: auto; max-height: 20; margin-top: 1; }
OptionList > .option-list--option { background: $bg; color: $fg; }
OptionList > .option-list--option-highlighted, OptionList:focus > .option-list--option-highlighted { background: $fg; color: $bg; text-style: bold; }
OptionList > .option-list--option-hover { background: $bg; color: $fg; text-style: underline; }
Input, Input:focus { background: $bg; color: $fg; border: solid $fg; margin-top: 1; }
Input > .input--cursor { background: $fg; color: $bg; }
#logbox { height: 1fr; }
#log { width: 100%; height: 100%; background: $bg; color: $fg; border: solid $fg; border-title-color: $fg;
       border-title-background: $bg; padding: 0 1; overflow-x: hidden; margin: 0 1; }
Toast { background: $bg; color: $fg; border: solid $fg; }
Toast .toast--title { color: $fg; text-style: bold; }
"""


class Zeta(App):
    # ZETA_ASCII=1 draws the frames with + - | for console fonts without box-drawing glyphs.
    CSS = CSS.replace("solid $fg", "ascii $fg") if os.environ.get("ZETA_ASCII") else CSS
    ENABLE_COMMAND_PALETTE = False

    def __init__(self, dry_run=True):
        self.cfg = dict(DEFAULTS)
        # what the Zeta kernel needs, read from this machine
        help_text = kernel_repo.ldso_help()
        self.cfg["cpu_v3"] = kernel_repo.x86_64_v3(help_text)
        self.cfg["kernel"] = kernel_repo.default_kernel(help_text)
        self.cfg["secure_boot"] = kernel_repo.live_secure_boot()
        self.cfg["mok_password"] = kernel_repo.mok_password()
        ids = gpu.nvidia_ids()
        self.cfg["nvidia"] = gpu.nvidia(ids)
        self.cfg["nvidia_seen"] = bool(ids)      # an NVIDIA GPU is there, supported or not
        self.cfg["nvidia_unread"] = ids is None  # the PCI bus could not be read
        self.dry_run = dry_run
        self.groups = questions()
        self.q = {entry[0]: entry for group in self.groups for entry in group}
        super().__init__()

    def get_css_variables(self):
        v = super().get_css_variables()
        v["fg"], v["bg"] = colors(self.cfg)
        return v

    def on_mount(self):
        self.push_screen(Splash())

    def run_tool(self, argv):
        """Hand the terminal to an external tool (nmtui, cfdisk), then come back."""
        if not shutil.which(argv[0]):
            return self.notify(f"{argv[0]} is not installed here", severity="warning")
        with self.suspend():
            subprocess.run(argv)


def main():
    real = "--real" in sys.argv
    if real and os.geteuid() != 0:
        sys.exit("--real needs root")
    Zeta(dry_run=not real).run()


if __name__ == "__main__":
    main()
