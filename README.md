# Zeta

A Fedora-based distro with an archinstall-style installer that runs in the tty.

- **Small ISO**: console only, no desktop on it. 664 MB at the last build, for a limit of 1.5 GB.
- **Desktops come from dnf**: GNOME, KDE Plasma, XFCE, LXQt, Cinnamon, MATE, Budgie, COSMIC,
  Sway, Hyprland, niri, river, labwc, i3, bspwm, awesome, Qtile, Openbox. The one you pick is
  downloaded during the install.
- **19 questions**, each answered by picking from a list or typing a value.
- **Black and white only**, white on black or black on white.
- **Kernels**: Zeta (the CachyOS kernel built and signed for Zeta, x86-64-v3 CPUs; see `kernel/`), Fedora,
  LTS, CachyOS, Xanmod (the last three from COPR, Secure Boot off).
- **NVIDIA and ZFS on the Zeta kernel**: its NVIDIA modules (open, and 580xx for older GPUs) and OpenZFS
  modules are built with it and signed with its build key, so they load under Secure Boot with no key
  of their own. The NVIDIA driver is installed when the machine has an NVIDIA GPU and RPM Fusion is chosen; ZFS when you install
  OpenZFS's `zfs` package, which takes `kernel-zeta-zfs` for its module.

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
| `tools/vm-test.md`, `tools/vm-install.py` | How the Zeta kernel, NVIDIA and ZFS were checked end to end in a VM, with and without Secure Boot, and the unattended test install it uses |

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
   from sysfs; the NVIDIA one decides on hybrid laptops) and RPM Fusion selected, the matching driver comes
   too: the open one, or 580xx for GPUs the open modules do not support, with the prebuilt `kernel-zeta-nvidia-*`
   module on the Zeta kernel and `akmod-nvidia*` on the others. Without RPM Fusion nothing NVIDIA is installed,
   and the last screen says so. On the Zeta kernel, if RPM Fusion no longer has the driver version its module
   is built for, the install goes on without the driver and `zeta update` installs it once the module catches up.
   `zeta kernel <name>` does the same when you switch kernel.
6. Bootloader, accounts, snapshots, services. SELinux relabels on first boot.

Without Secure Boot, the Zeta kernel boots from the first boot. Under Secure Boot, the first boot shows MokManager
once, as Fedora does for akmods: Enroll MOK, Continue, Yes, then the password the installer's last screen gives.
That one request holds the Zeta key and the akmods and DKMS keys. The computer then starts on the Fedora kernel,
which makes the Zeta kernel the default: one more restart and the Zeta kernel runs. With the Fedora kernel, an NVIDIA
GPU and Secure Boot, the same screen enrols the akmods key (and the DKMS key, if DKMS is installed), so the NVIDIA
driver loads. `zeta kernel fedora` (or another non-Zeta kernel) queues the same request under Secure Boot when it
installs the NVIDIA driver and the akmods key is not enrolled yet, and prints the password.

## On the installed system: the zeta command

| Command | What it does |
| --- | --- |
| `zeta update [-y]` | dnf, Flatpak and firmware updates, with a snapper snapshot before and after (Btrfs) |
| `zeta desktop [list]` | the desktops, `*` for the installed ones |
| `zeta desktop add NAME` / `remove NAME` | install or remove a desktop, with the Zeta wallpaper and login screen; without a desktop, boot to the console |
| `zeta theme [dark\|light]` | white on black or black on white: wallpaper, login, lock screen, boot splash, GRUB, the open session |
| `zeta kernel [list]` / `zeta kernel NAME [--force]` | install zeta (the signed CachyOS kernel, see `kernel/`), fedora, lts, cachyos or xanmod and boot it by default (COPR kernels refuse Secure Boot unless `--force`) |
| `zeta logo [SIZE]` | logo size (also `zeta-logo`) |
| `zeta hold` | dnf runs it before each command: with the Zeta kernel, the NVIDIA and ZFS userspace stay at the versions its modules were built for |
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
- every Fedora package and group named in `config.py` is known to dnf, the desktop groups included;
- the Zeta kernel, from a local build signed with a test key, installed by the installer in a VM with and
  without Secure Boot (Microsoft keys, like a shop-bought PC): MokManager once, then the Zeta kernel boots
  by default, `modprobe zfs` works and the NVIDIA module is signed with the kernel's build key. See
  `tools/vm-test.md`. The Zeta kernel repository is not published yet, so the installer cannot install it.

Not tested yet: an install with a desktop, the COPR kernels and Hyprland, systemd-boot (marked
experimental), manual partitioning, the swap file, Wi-Fi, and real hardware. During the test
install the screen went black once until a key was pressed; the install itself kept running.

The live console is kmscon on Fedora 44 and later. If the frames ever show as garbage, start
the installer with `ZETA_ASCII=1`.

Zeta is not affiliated with the Fedora Project.
