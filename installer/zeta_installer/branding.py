"""Files that turn the installed system into Zeta (strictly black and white)."""
import json

from .config import KEYMAPS, colors
from . import logo

THEME_DIR = "/usr/share/plymouth/themes/zeta"
GRUB_THEME_DIR = "/boot/grub2/themes/zeta"
LOGO_TXT = "/usr/share/zeta/logo.txt"
LOGO_PX = (360, 383)   # size of assets/logo-*.png, see tools/make_logo.py


def distro_id(cfg) -> str:
    return "".join(c for c in cfg["distro_name"].lower() if c.isalnum()) or "zeta"


def graphic(cfg) -> bool:
    """True when the boot screens show the branding image rather than the name alone."""
    return cfg["boot_theme"] == "logo"


def os_release(cfg, releasever: str) -> str:
    name = cfg["distro_name"]
    return (
        f'NAME="{name}"\n'
        f'VERSION="{releasever}"\n'
        f"ID={distro_id(cfg)}\n"
        "ID_LIKE=fedora\n"
        f"VERSION_ID={releasever}\n"
        f'PRETTY_NAME="{name} {releasever}"\n'
        'ANSI_COLOR="1;37"\n'
        f"LOGO={distro_id(cfg)}\n"
        'HOME_URL="https://codeberg.org/tfemdev/zeta-linux"\n'
    )


def issue(cfg) -> str:
    return logo.render(cfg["logo"], cfg["distro_name"]) + "\n\n\\n (\\l)\n\n"


def logo_txt(cfg) -> str:
    return logo.render(cfg["logo"], cfg["distro_name"]) + "\n"


def fastfetch(cfg) -> str:
    conf = {
        "logo": {"type": "file", "source": LOGO_TXT, "color": {"1": "white"}},
        "display": {"color": {"keys": "white", "title": "white"}},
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
    """Centred scythe with the name under it, over a thin progress line."""
    fg, bg = colors(cfg)
    lines = [
        f"Window.SetBackgroundTopColor({_rgb(bg)});",
        f"Window.SetBackgroundBottomColor({_rgb(bg)});",
        "cx = Window.GetX() + Window.GetWidth() / 2;",
        "cy = Window.GetY() + Window.GetHeight() / 2;",
        f'name.image = Image.Text("{logo.spaced(cfg["distro_name"])}", {_rgb(fg)});',
        "name.sprite = Sprite(name.image);",
    ]
    if graphic(cfg):
        lines += [
            'mark.image = Image("logo.png");',
            "mark.sprite = Sprite(mark.image);",
            "mark.sprite.SetPosition(cx - mark.image.GetWidth() / 2, cy - mark.image.GetHeight() / 2 - 40, 1);",
            "name.y = cy + mark.image.GetHeight() / 2 - 10;",
        ]
    else:
        lines.append("name.y = cy - name.image.GetHeight() / 2;")
    lines += [
        "name.sprite.SetPosition(cx - name.image.GetWidth() / 2, name.y, 1);",
        'bar.image = Image("bar.png");',
        "bar.width = Math.Int(Window.GetWidth() / 6);",
        "bar.sprite = Sprite();",
        "bar.sprite.SetPosition(cx - bar.width / 2, name.y + name.image.GetHeight() + 24, 1);",
        "fun progress_callback(duration, progress) {",
        "    w = Math.Int(bar.width * progress);",
        "    if (w < 1) w = 1;",
        "    bar.sprite.SetImage(bar.image.Scale(w, 2));",
        "}",
        "Plymouth.SetBootProgressFunction(progress_callback);",
    ]
    return "\n".join(lines) + "\n"


def grub_theme(cfg) -> str:
    fg, bg = colors(cfg)
    font = '"Unifont Regular 16"'
    parts = [f'title-text: ""\ndesktop-color: "{bg}"\nterminal-font: {font}\n']
    top = 14
    if graphic(cfg):
        w = 180
        h = LOGO_PX[1] * w // LOGO_PX[0]
        parts.append(f'+ image {{\n  file = "logo.png"\n  left = 50%-{w // 2}\n  top = 6%\n  width = {w}\n  height = {h}\n}}\n')
        top = 38
    parts.append(f'+ label {{\n  text = "{logo.spaced(cfg["distro_name"])}"\n  left = 0\n  width = 100%\n'
                 f'  top = {top}%\n  align = "center"\n  font = {font}\n  color = "{fg}"\n}}\n')
    parts.append(f'+ boot_menu {{\n  left = 25%\n  top = {top + 10}%\n  width = 50%\n  height = {80 - top}%\n'
                 f'  item_font = {font}\n  item_color = "{fg}"\n  selected_item_color = "{bg}"\n'
                 '  selected_item_pixmap_style = "select_*.png"\n'
                 '  item_height = 28\n  item_padding = 8\n  item_spacing = 4\n  scrollbar = false\n}\n')
    parts.append(f'+ progress_bar {{\n  id = "__timeout__"\n  left = 25%\n  top = 94%\n  width = 50%\n  height = 4\n'
                 f'  show_text = false\n  fg_color = "{fg}"\n  bg_color = "{bg}"\n  border_color = "{fg}"\n}}\n')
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
