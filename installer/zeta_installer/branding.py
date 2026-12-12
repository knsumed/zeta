"""Files that turn the installed system into Zeta (strictly black and white)."""
import json

from .config import KEYMAPS, colors
from . import logo

THEME_DIR = "/usr/share/plymouth/themes/zeta"
GRUB_THEME_DIR = "/boot/grub2/themes/zeta"
LOGO_TXT = "/usr/share/zeta/logo.txt"
LOGO_PX = (360, 383)   # size of assets/logo-*.png, see tools/make_logo.py
GRUB_LOGO_PX = (120, 127)   # size of assets/logo-small-*.png


def distro_id(cfg) -> str:
    return "".join(c for c in cfg["distro_name"].lower() if c.isalnum()) or "zeta"


def graphic(cfg) -> bool:
    """True when the boot screens show the branding image rather than the name alone."""
    return cfg["boot_theme"] == "logo"


def os_release(cfg, releasever: str) -> str:
    """os-release. ID is fixed at install (cfg["os_id"] once recorded): renaming keeps it."""
    name, os_id = cfg["distro_name"], cfg.get("os_id") or distro_id(cfg)
    return (
        f'NAME="{name}"\n'
        f'VERSION="{releasever}"\n'
        f"ID={os_id}\n"
        "ID_LIKE=fedora\n"
        f"VERSION_ID={releasever}\n"
        f'PRETTY_NAME="{name} {releasever}"\n'
        'ANSI_COLOR="1;37"\n'
        f"LOGO={os_id}\n"
        'HOME_URL="https://github.com/knsumed/zeta"\n'
    )


def copr_vendor_conf(releasever: str) -> str:
    """Fedora's generic-release ships /usr/share/dnf/plugins/copr.vendor.conf with an unexpanded
    "releasever = %{releasever}", so "dnf copr enable" asks Copr for fedora-%{releasever} and
    fails. This one, in /etc, is read after it and wins."""
    return f"[main]\ndistribution = fedora\nreleasever = {releasever}\n"


# generic-release-common also replaces /etc/os-release and /etc/issue with Generic ones each
# time it is updated (a new Fedora, or a plain update): dnf then runs "zeta refresh".
DNF_ACTION = "post_transaction:generic-release-common:in::/usr/bin/zeta refresh\n"


ZSHRC = """\
# zsh, the default shell on Zeta. A short start: change anything.
HISTFILE=~/.zsh_history
HISTSIZE=10000
SAVEHIST=10000
setopt hist_ignore_dups share_history interactive_comments autocd
bindkey -e
autoload -Uz compinit && compinit
zstyle ':completion:*' menu select
PROMPT='%n@%m %~ %# '
"""


WALLPAPER_DIR = "/usr/share/backgrounds/zeta"
KDE_LNF = "org.zeta.desktop"


def kde_wallpaper_metadata() -> str:
    return json.dumps({"KPlugin": {"Id": "Zeta", "Name": "Zeta", "Authors": [{"Name": "Zeta"}],
                                   "License": "CC-BY-SA-4.0"}}, indent=2) + "\n"


def kde_lnf_metadata() -> str:
    return json.dumps({"KPackageStructure": "Plasma/LookAndFeel", "X-Plasma-APIVersion": "2",
                       "KPlugin": {"Id": KDE_LNF, "Name": "Zeta", "Description": "Zeta, black and white",
                                   "Authors": [{"Name": "Zeta"}], "License": "GPL-2.0-or-later"}},
                      indent=2) + "\n"


def kde_lnf_defaults(cfg) -> str:
    """Plasma's own settings for a fresh account: Breeze in the chosen colours, the Zeta wallpaper."""
    dark = cfg["theme"] == "dark"
    return (
        "[kdeglobals][KDE]\nwidgetStyle=Breeze\n\n"
        f"[kdeglobals][General]\nColorScheme={'BreezeDark' if dark else 'BreezeLight'}\n\n"
        f"[kdeglobals][Icons]\nTheme={'breeze-dark' if dark else 'breeze'}\n\n"
        f"[plasmarc][Theme]\nname={'breeze-dark' if dark else 'default'}\n\n"
        "[Wallpaper]\nImage=Zeta\n\n"
        "[kcminputrc][Mouse]\ncursorTheme=breeze_cursors\n\n"
        "[kwinrc][org.kde.kdecoration2]\nlibrary=org.kde.breeze\ntheme=Breeze\n\n"
        # No splash between login and desktop. Engine=none, or plasma-ksplash.service fails at each login.
        "[ksplashrc][KSplash]\nEngine=none\nTheme=None\n"
    )


def gnome_background_override() -> str:
    light, dark = f"file://{WALLPAPER_DIR}/zeta-light.png", f"file://{WALLPAPER_DIR}/zeta-dark.png"
    return (f"[org.gnome.desktop.background]\npicture-uri='{light}'\npicture-uri-dark='{dark}'\n"
            "picture-options='zoom'\nprimary-color='#000000'\n\n"
            f"[org.gnome.desktop.screensaver]\npicture-uri='{dark}'\n")


def issue(cfg) -> str:
    return logo.render(cfg["logo"], cfg["distro_name"]) + "\n\n\\n (\\l)\n\n"


def logo_txt(cfg) -> str:
    return logo.render(cfg["logo"], cfg["distro_name"]) + "\n"


def fastfetch(cfg) -> str:
    conf = {
        "logo": {"type": "file", "source": LOGO_TXT, "color": {"1": "white"}},
        # percent.type 1 is the plain number; its colours are reset so that nothing turns green or red
        "display": {"color": {"keys": "white", "title": "white"},
                    "percent": {"type": 1, "color": {"green": "default", "yellow": "default", "red": "default"}}},
        "modules": ["title", "separator", "os", "kernel", "uptime", "packages", "shell",
                    "de", "wm", "terminal", "cpu", "gpu", "memory", "disk"],
    }
    return json.dumps(conf, indent=2) + "\n"


def x11_keyboard(cfg) -> str:
    _, layout, variant = KEYMAPS[cfg["keymap"]]
    opt = f'    Option "XkbVariant" "{variant}"\n' if variant else ""
    return ('Section "InputClass"\n    Identifier "system-keyboard"\n    MatchIsKeyboard "on"\n'
            f'    Option "XkbLayout" "{layout}"\n{opt}EndSection\n')


def _rgb(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return ", ".join(f"{int(h[i:i + 2], 16) / 255:.2f}" for i in (0, 2, 4))


def plymouth_theme(cfg) -> str:
    return ("[Plymouth Theme]\n"
            f"Name={cfg['distro_name']}\n"
            "Description=Black and white boot splash\n"
            "ModuleName=script\n\n[script]\n"
            f"ImageDir={THEME_DIR}\nScriptFile={THEME_DIR}/zeta.script\n")


def plymouth_script(cfg) -> str:
    """Centred scythe over a thin progress line. No text: drawing text needs Plymouth's label
    plugin, and plymouthd crashes at boot when a script asks for text without it."""
    fg, bg = colors(cfg)
    lines = [
        f"Window.SetBackgroundTopColor({_rgb(bg)});",
        f"Window.SetBackgroundBottomColor({_rgb(bg)});",
        "cx = Window.GetX() + Window.GetWidth() / 2;",
        "cy = Window.GetY() + Window.GetHeight() / 2;",
        "bar.y = cy;",
    ]
    if graphic(cfg):
        lines += [
            'mark.image = Image("logo.png");',
            "mark.sprite = Sprite(mark.image);",
            "mark.sprite.SetPosition(cx - mark.image.GetWidth() / 2, cy - mark.image.GetHeight() / 2 - 30, 1);",
            "bar.y = cy + mark.image.GetHeight() / 2 + 10;",
        ]
    lines += [
        'bar.image = Image("bar.png");',
        "bar.width = Math.Int(Window.GetWidth() / 6);",
        "bar.sprite = Sprite();",
        "bar.sprite.SetPosition(cx - bar.width / 2, bar.y, 1);",
        "fun progress_callback(duration, progress) {",
        "    w = Math.Int(bar.width * progress);",
        "    if (w < 1) w = 1;",
        "    bar.sprite.SetImage(bar.image.Scale(w, 2));",
        "}",
        "Plymouth.SetBootProgressFunction(progress_callback);",
    ]
    return "\n".join(lines) + "\n"


def grub_theme(cfg) -> str:
    """Logo, name, menu and countdown in one centred column. GRUB draws an image at its own
    size whatever the theme asks for, hence the small logo; offsets from it are in pixels."""
    fg, bg = colors(cfg)
    font = '"Unifont Regular 16"'
    parts = [f'title-text: ""\ndesktop-color: "{bg}"\nterminal-font: {font}\n']
    y = 0
    if graphic(cfg):
        w, h = GRUB_LOGO_PX
        parts.append(f'+ image {{\n  file = "logo.png"\n  left = 50%-{w // 2}\n  top = 16%\n  width = {w}\n  height = {h}\n}}\n')
        y = h + 28
    parts.append(f'+ label {{\n  text = "{logo.spaced(cfg["distro_name"])}"\n  left = 0\n  width = 100%\n'
                 f'  top = 16%+{y}\n  align = "center"\n  font = {font}\n  color = "{fg}"\n}}\n')
    parts.append(f'+ boot_menu {{\n  left = 50%-260\n  top = 16%+{y + 56}\n  width = 520\n  height = 40%\n'
                 f'  item_font = {font}\n  item_color = "{fg}"\n  selected_item_color = "{bg}"\n'
                 '  selected_item_pixmap_style = "select_*.png"\n'
                 '  icon_width = 0\n  icon_height = 0\n  item_icon_space = 12\n'
                 '  item_height = 28\n  item_padding = 12\n  item_spacing = 4\n  scrollbar = false\n}\n')
    parts.append('+ label {\n  id = "__timeout__"\n  text = "Starting in %d s"\n  left = 0\n  width = 100%\n'
                 f'  top = 100%-56\n  align = "center"\n  font = {font}\n  color = "{fg}"\n}}\n')
    return "\n".join(parts)


def default_grub(cfg) -> str:
    lines = [
        "GRUB_TIMEOUT=5",
        f'GRUB_DISTRIBUTOR="{cfg["distro_name"]}"',
        "GRUB_DEFAULT=saved",
        "GRUB_DISABLE_SUBMENU=true",
        'GRUB_CMDLINE_LINUX="rhgb quiet"',
        "GRUB_DISABLE_RECOVERY=true",
        "GRUB_ENABLE_BLSCFG=true",
    ]
    if cfg["boot_theme"] == "off":
        lines.append('GRUB_TERMINAL_OUTPUT="console"')
    else:
        lines += ['GRUB_TERMINAL_OUTPUT="gfxterm"', f"GRUB_THEME={GRUB_THEME_DIR}/theme.txt"]
    return "\n".join(lines) + "\n"
