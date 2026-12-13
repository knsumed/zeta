# Zeta

A Fedora-based distro with an archinstall-style installer that runs in the tty.

- **Small ISO**: console only, no desktop on it. 664 MB at the last build, for a limit of 1.5 GB.
- **Desktops come from dnf**: GNOME, KDE Plasma, XFCE, LXQt, Cinnamon, MATE, Budgie, COSMIC,
  Sway, Hyprland, niri, river, labwc, i3, bspwm, awesome, Qtile, Openbox. The one you pick is
  downloaded during the install.
- **19 questions**, each answered by picking from a list or typing a value.
- **Black and white only**, white on black or black on white.
- **Kernels**: Fedora, LTS, CachyOS, Xanmod (the last three from COPR, Secure Boot off).

![menu](docs/screenshots/dark-2-menu.png)

## Layout

| Path | What it is |
| --- | --- |
| `installer/zeta_installer/` | The installer: `app.py` (TUI), `install.py` (the plan and its execution), `branding.py` (os-release, Plymouth, GRUB, fastfetch), `config.py` (option lists), `logo.py` |
| `installer/tests/` | Tests: the plan as data, and the TUI driven headlessly |
| `iso/` | `zeta.ks.in` (kickstart) and `build-iso.sh` |
| `branding/scythe-source.jpg` | Source picture of the logo |
| `tools/make_logo.py` | Regenerates the ASCII logo (jp2a) and the boot PNGs from the source picture |
| `tools/screenshots.py` | Regenerates `docs/screenshots/` |
| `site/` | The website: static HTML and one stylesheet, no build step |

## Try the installer (dry run, touches nothing)

    pip install textual
    cd installer && python3 -m zeta_installer

Without `--real` it only prints the commands it would run. `--real` needs root and is what the
ISO starts on tty1.

## Run the tests

    cd installer && pip install textual pytest && python3 -m pytest

## Build the ISO

On Fedora, as root, with SELinux permissive:

    sudo setenforce 0
    sudo ./iso/build-iso.sh          # or: ./iso/build-iso.sh 45

The script embeds the installer in the kickstart, runs `livemedia-creator`, writes
`out/zeta-<release>-x86_64.iso` and fails if the ISO is over 1.5 GB.

## How an install works

1. Partition and format (automatic: EFI + /boot + root; manual: `cfdisk`, an existing EFI partition is kept).
2. `dnf --installroot` installs the base system, with `generic-release` and `generic-logos` in place of Fedora's.
3. Identity is written (os-release, logo, hostname, locale, keyboard, boot splash).
4. Extra repositories are enabled (RPM Fusion, COPR for the chosen kernel or desktop).
5. Inside the new system, dnf installs the kernel, the desktop and the extra packages. With an NVIDIA GPU (read
   from `lspci -nn`; the NVIDIA one decides on hybrid laptops) and RPM Fusion selected, the matching driver comes
   too: the open one, or 580xx for GPUs the open modules do not support, with the prebuilt `kernel-zeta-nvidia-*`
   module on the Zeta kernel and `akmod-nvidia*` on the others. Without RPM Fusion nothing NVIDIA is installed,
   and the last screen says so. `zeta kernel <name>` does the same when you switch kernel.
6. Bootloader, accounts, snapshots, services. SELinux relabels on first boot.

## On the installed system: the zeta command

| Command | What it does |
| --- | --- |
| `zeta update [-y]` | dnf, Flatpak and firmware updates, with a snapper snapshot before and after (Btrfs) |
| `zeta desktop [list]` | the desktops, `*` for the installed ones |
| `zeta desktop add NAME` / `remove NAME` | install or remove a desktop, with the Zeta wallpaper and login screen; without a desktop, boot to the console |
| `zeta theme [dark\|light]` | white on black or black on white: wallpaper, login, lock screen, boot splash, GRUB, the open session |
| `zeta kernel [list]` / `zeta kernel NAME [--force]` | install zeta (the signed CachyOS kernel, see `kernel/`), fedora, lts, cachyos or xanmod and boot it by default (COPR kernels refuse Secure Boot unless `--force`) |
| `zeta logo [SIZE]` | logo size (also `zeta-logo`) |
| `zeta refresh` | puts the name and logo back after a generic-release update (dnf runs it) |

`zeta COMMAND --help` tells more. Commands that change the system ask for the sudo password.

## Status

Checked on Fedora 45:

- the test suite;
- the ISO build: 664 MB;
- the ISO boots under UEFI in a QEMU virtual machine, straight into the installer;
- a full install in that machine with the default answers (automatic partitioning, Btrfs,
  GRUB, Fedora kernel, RPM Fusion and Flathub, no desktop). The installed system starts from
  its disk: GRUB theme, boot splash, login, snapper configuration, SELinux enforcing, no failed unit;
- every Fedora package and group named in `config.py` is known to dnf, the desktop groups included.

Not tested yet: an install with a desktop, the COPR kernels and Hyprland, systemd-boot (marked
experimental), manual partitioning, the swap file, Wi-Fi, and real hardware. During the test
install the screen went black once until a key was pressed; the install itself kept running.

The live console is kmscon on Fedora 44 and later. If the frames ever show as garbage, start
the installer with `ZETA_ASCII=1`.

Zeta is not affiliated with the Fedora Project.
