"""Option lists and defaults for the Zeta installer.

Package and COPR names were checked against Fedora rawhide and the COPR
API in December 2026; see README for what still needs a real-hardware run.
"""

GRAPHICAL_BASE = ["@fonts", "@hardware-support", "@multimedia", "@networkmanager-submodules"]
X11_BASE = ["@base-x", "xorg-x11-xinit"]

# key: (label, packages, default display manager, COPR needed or None, needs X11)
DESKTOPS = {
    "none": ("None (console only)", [], "none", None, False),
    "gnome": ("GNOME", ["@gnome-desktop"], "gdm", None, False),
    "kde": ("KDE Plasma", ["@kde-desktop"], "plasmalogin", None, False),
    "xfce": ("XFCE", ["@xfce-desktop"], "lightdm", None, True),
    "lxqt": ("LXQt", ["@lxqt-desktop"], "sddm", None, True),
    "cinnamon": ("Cinnamon", ["@cinnamon-desktop"], "lightdm", None, True),
    "mate": ("MATE", ["@mate-desktop"], "lightdm", None, True),
    "budgie": ("Budgie", ["@budgie-desktop"], "lightdm", None, True),
    "cosmic": ("COSMIC", ["@cosmic-desktop"], "cosmic-greeter", None, False),
    "sway": ("Sway (tiling Wayland)", ["sway", "waybar", "foot", "fuzzel"], "sddm", None, False),
    "hyprland": ("Hyprland (tiling Wayland, COPR)", ["hyprland", "waybar", "foot", "fuzzel"],
                 "sddm", "lionheartp/Hyprland", False),
    "niri": ("niri (scrolling Wayland)", ["niri", "waybar", "foot", "fuzzel"], "sddm", None, False),
    "river": ("river (tiling Wayland)", ["river", "waybar", "foot", "fuzzel"], "sddm", None, False),
    "labwc": ("labwc (stacking Wayland)", ["labwc", "waybar", "foot", "fuzzel"], "sddm", None, False),
    "i3": ("i3 (tiling X11)", ["i3", "i3status", "dmenu", "alacritty"], "lightdm", None, True),
    "bspwm": ("bspwm (tiling X11)", ["bspwm", "sxhkd", "polybar", "dmenu", "alacritty"], "lightdm", None, True),
    "awesome": ("awesome (tiling X11)", ["awesome", "alacritty"], "lightdm", None, True),
    "qtile": ("Qtile (tiling, Python)", ["qtile", "alacritty"], "lightdm", None, True),
    "openbox": ("Openbox (stacking X11)", ["openbox", "rofi", "alacritty"], "lightdm", None, True),
}

# key: (label, packages)
DISPLAY_MANAGERS = {
    "auto": ("Automatic (matches the desktop)", []),
    "gdm": ("GDM", ["gdm"]),
    "sddm": ("SDDM", ["sddm"]),
    "plasmalogin": ("Plasma Login", ["plasma-login-manager"]),
    "lightdm": ("LightDM", ["lightdm", "lightdm-gtk"]),
    "cosmic-greeter": ("COSMIC Greeter", ["cosmic-greeter"]),
    "none": ("None (start from the tty)", []),
}

# key: (label, packages, COPR or None)
KERNELS = {
    "fedora": ("Fedora standard (Secure Boot OK)", ["kernel"], None),
    "lts": ("LTS 6.18 (COPR, no Secure Boot)", ["kernel-longterm"], "kwizart/kernel-longterm-6.18"),
    "cachyos": ("CachyOS (COPR, no Secure Boot)", ["kernel-cachyos"], "bieszczaders/kernel-cachyos"),
    "xanmod": ("Xanmod edge (COPR, no Secure Boot)", ["kernel-xanmod-edge"], "rmnscnce/kernel-xanmod"),
}

# Strictly black and white. key: (label, foreground, background)
THEMES = {
    "dark": ("White on black", "#ffffff", "#000000"),
    "light": ("Black on white", "#000000", "#ffffff"),
}

LANGUAGES = ["en_US.UTF-8", "en_GB.UTF-8", "fr_FR.UTF-8", "fr_BE.UTF-8", "fr_CA.UTF-8", "fr_CH.UTF-8",
             "es_ES.UTF-8", "de_DE.UTF-8", "it_IT.UTF-8", "pt_BR.UTF-8"]

# console keymap: (label, X11 layout, X11 variant)
KEYMAPS = {
    "us": ("US (QWERTY)", "us", ""),
    "uk": ("UK", "gb", ""),
    "fr": ("French (AZERTY)", "fr", ""),
    "fr-bepo": ("French (BEPO)", "fr", "bepo"),
    "be-latin1": ("Belgian", "be", ""),
    "fr_CH": ("Swiss French", "ch", "fr"),
    "cf": ("Canadian French", "ca", ""),
    "de": ("German", "de", ""),
    "es": ("Spanish", "es", ""),
    "it": ("Italian", "it", ""),
}

TIMEZONES = ["UTC", "Europe/Paris", "Europe/Brussels", "Europe/Zurich", "Europe/London", "Europe/Berlin",
             "Europe/Madrid", "America/Montreal", "America/New_York", "America/Sao_Paulo",
             "Africa/Casablanca", "Africa/Algiers", "Africa/Tunis", "Indian/Reunion", "Asia/Tokyo"]

DEFAULTS = {
    "language": "en_US.UTF-8",
    "keymap": "us",
    "timezone": "UTC",
    "network": "auto",
    "disk": "",
    "partitioning": "auto",        # auto | manual
    "part_efi": "", "part_boot": "", "part_root": "",   # manual mode only
    "filesystem": "btrfs",         # btrfs (+ snapshots) | ext4
    "bootloader": "grub",          # grub | systemd-boot
    "kernel": "fedora",
    "swap": "zram",                # zram | file | none
    "hostname": "zeta",
    "username": "",
    "password": "",
    "root_mode": "sudo",           # sudo | both | root
    "desktop": "none",
    "display_manager": "auto",
    "repos": "both",               # both | rpmfusion | flatpak | none
    "extra_packages": "",
    "distro_name": "Zeta",
    "logo": "scythe-medium",            # ASCII logo, a key of logo.VARIANTS
    "boot_theme": "logo",          # boot splash, not asked: logo (branding image) | text | off
    "theme": "dark",               # dark (white on black) | light (black on white)
}


def colors(cfg):
    """(foreground, background) hex pair for the chosen theme."""
    _, fg, bg = THEMES[cfg["theme"]]
    return fg, bg
