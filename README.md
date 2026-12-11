# Zeta

A Fedora-based distro with an archinstall-style installer that runs in the tty.

- **Small ISO**: console only, no desktop on it (target well under the 1.5 GB limit).
- **Desktops come from dnf**: GNOME, KDE Plasma, XFCE, LXQt, Cinnamon, MATE, Budgie, COSMIC,
  Sway, Hyprland, niri, river, labwc, i3, bspwm, awesome, Qtile, Openbox. The one you pick is
  downloaded during the install.
- **20 questions**, each answered by picking from a list or typing a value.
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
5. Inside the new system, dnf installs the kernel, the desktop and the extra packages.
6. Bootloader, accounts, snapshots, services. SELinux relabels on first boot.

## Status

Checked: the test suite, the TUI in dry-run mode, that the individual packages named in
`config.py` and `iso/zeta.ks.in` exist in Fedora rawhide, and that the COPR projects build for Fedora 45.
The desktop group names (`@kde-desktop` and so on) were not checked.

Not yet run: the ISO build, and a real install on a machine or VM. Expect to fix things on the
first real run, in particular the systemd-boot path (marked experimental), the desktop group
names, and the console font on the live ISO. If the frames show as garbage on the tty, start the
installer with `ZETA_ASCII=1`.

Zeta is not affiliated with the Fedora Project.
