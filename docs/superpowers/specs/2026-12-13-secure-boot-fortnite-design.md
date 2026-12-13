# Secure Boot and Fortnite: design

> **Superseded in part (owner, 13 December 2026):** "oublie le kernel eac", "fais juste que tout marche", "ça doit marcher comme Fedora, out of the box". Dropped: the CachyOS EAC kernel and its packaging, `zeta fortnite`, the installer's "Zeta + Fortnite" choice, the firmware-db key setup (`zeta secureboot`) and the removal of MOK. Secure Boot stays on the MOK flow of `2026-12-12-kernel-zeta-design.md`. Still in force: the kernel-zeta NVIDIA open / 580xx / ZFS subpackages signed with the kernel's build key, the version gate, `versions.json`, the userspace versionlock, and automatic NVIDIA driver choice by PCI id. Plan: `docs/superpowers/plans/2026-12-13-secure-boot-fortnite.md`.


Supersedes, in `2026-12-12-kernel-zeta-design.md`: question 13 (MOK enrolment), the MOK parts of
"Installer" and "`zeta kernel`", "NVIDIA and ZFS", and the call "Default kernel until the key is
confirmed". Everything else there stands.

## Intent

The owner wants Fortnite to run on Zeta. Since 2 December 2026 Fortnite runs on Linux (beta,
through Proton) with Easy Anti-Cheat Linux v2 (EAC v2). EAC v2 only lets the game start when the
machine was booted in a way Epic can verify, and it refuses self-built kernels. CachyOS, which
Zeta's kernel follows, answered this with a separate kernel, `linux-cachyos-eac`, signed with a
key Epic trusts, booted only when the player wants to play. The owner chose to adopt CachyOS's
model: the Zeta kernel for everyday use, the CachyOS EAC kernel on demand for Fortnite.

## What EAC v2 checks (Epic, 14 October and 2 December 2026)

1. The kernel and every out-of-tree module of the boot session that runs the game are signed
   with a well-known key (Fedora, Ubuntu, Debian, openSUSE, Universal Blue, Microsoft, …, and
   the CachyOS EAC CA, which Epic trusts).
2. **Every enrolled MOK is well-known.** Epic's rule, stated in its FAQ: enrolled MOKs are
   typically trusted for module signatures, so EAC v2 requires all of them to be well-known, and
   own keys must go in the firmware's Secure Boot database (db) instead. Epic's FAQ also says own
   keys in db, PK and KEK are fine: the well-known rule applies to what verifies the boot chain
   and the modules of the session that runs the game (CachyOS's setup, tested by Epic, has the
   user's own PK/KEK/db).
3. TPM 2.0, Secure Boot on, measured boot.
4. IOMMU on, passthrough off; kernel lockdown in integrity mode; kexec disabled; BPF LSM active.
5. Tournaments are not allowed on Linux (Epic's rule). Steam Deck is not supported (Epic's rule).

Point 2 is why the MOK design of the kernel-zeta spec has to go: it enrolled the Zeta key and
locally generated akmods/DKMS keys as MOKs, which would make Fortnite refuse to start even on
the EAC kernel.

## Goals

- The Zeta kernel stays the everyday kernel, Secure Boot on, NVIDIA and ZFS included.
- `zeta fortnite` boots, once, into an EAC-compatible session (CachyOS EAC kernel); the next
  reboot is the normal system again.
- No MOK at all on a Zeta machine. No MokManager screen, no one-time password.
- NVIDIA: Turing and newer (open modules) and Maxwell, Pascal, Volta (580xx branch), on both
  kernels. ZFS on both kernels.
- Every key, kernel and module that reaches a machine is verified before it is published.

## Non-goals

- Tournaments, Steam Deck (Epic's rules).
- Installing the Epic Games Launcher or Fortnite itself (later: the installer's Applications
  checklist).
- Getting the Zeta key onto Epic's well-known list (possible later; see "Later").
- Secure Boot with Zeta's systemd-boot option (see "Bootloader").

## Anti-goals

- Secure Boot silently turned off, or the user told to turn it off for good.
- A private key of the owner (Zeta signing keys) on a user's machine or in CI logs.
- A CachyOS file changed after CachyOS signed it.
- A kernel published whose NVIDIA or ZFS modules do not match the userspace versions in the
  repositories the user installs from (black screen, or ZFS pool not imported).
- A machine left unbootable by a failed key enrolment.

## Approaches considered

- **A. CachyOS's model (chosen by the owner).** Own keys + Microsoft + Zeta + CachyOS EAC CA in
  the firmware's db (one-time Setup Mode in the BIOS); NVIDIA/ZFS prebuilt and signed for both
  kernels; EAC kernel repackaged from CachyOS; `zeta fortnite` boots it on demand.
- B. Fortnite-only mode: EAC kernel offered only on machines without the Zeta kernel under
  Secure Boot. Far less work, but Secure Boot forces a choice between the two kernels.
- C. Get the Zeta key on Epic's list. The only way the Zeta kernel itself runs Fortnite, but
  Epic decides and the delay is unknown. Kept for later.

## The how

### Keys on a Zeta machine

Secure Boot variables after setup:

| Variable | Contents |
|---|---|
| PK | the machine's own Platform Key (generated on the machine) |
| KEK | the machine's own KEK, Microsoft's KEK CAs (2011, 2023), the firmware's default KEKs if any |
| db | Microsoft's db certificates (Windows PCA 2011, UEFI CA 2011, Windows UEFI CA 2023, UEFI CA 2023, Option ROM UEFI CA 2023), the firmware's default db entries if any, the **Zeta Secure Boot** certificate, the **CachyOS EAC CA** |
| dbx | restored from the firmware's default (`dbxDefault`) if Setup Mode emptied it, else untouched |
| MokList | empty |

- Microsoft's keys keep Windows (dual boot), shim, Fedora's GRUB and GPU option ROMs booting.
  The firmware's own defaults (`KEKDefault`, `dbDefault`) are kept when the firmware has them,
  as `sbctl --firmware-builtin` does, for OEM option ROMs.
- The own PK/KEK private keys stay on the machine, in `/var/lib/zeta/secureboot/`, root only
  (0600). They are needed later to add a certificate (a rotated Zeta or CachyOS key) without
  Setup Mode again. Nothing is signed with them in normal operation. (Call: keep them, as
  CachyOS does with sbctl; deleting them would force Setup Mode for every future change.)
- Enrolment uses Fedora's `efitools` (`cert-to-efi-sig-list`, `sign-efi-sig-list`,
  `efi-updatevar`), not sbctl, which Fedora does not package. Order: dbx, db, KEK, then PK last
  (PK ends Setup Mode). dbx: the newest of the backup taken before enrolment and `dbxDefault`;
  fwupd's dbx updates keep it current afterwards. Microsoft's certificates ship in a Zeta package (`zeta-secureboot-certs`),
  checked against their published SHA-256 fingerprints in a test.
- Before writing anything, the current variables are saved to
  `/var/lib/zeta/secureboot/backup-<date>/`, so a failed enrolment can be explained and undone
  from the firmware's "restore factory keys".

### Normal boot (unchanged chain, no MOK)

Firmware → shim (Microsoft) → Fedora's GRUB (Fedora, via shim) → kernel.

- shim accepts a kernel signed by a certificate in db, so kernel-zeta (signed by the Zeta key,
  now in db) boots without MOK. The Fedora kernel boots through shim's Fedora certificate.
- kernel-zeta's modules, including NVIDIA and ZFS, are signed with the kernel's own build key
  (`MODULE_SIG_ALL`), which is built into kernel-zeta. Nothing is signed on the machine.
- The Fedora kernel stays as a fallback in the menu. Under Secure Boot it has no NVIDIA or ZFS
  module: db certificates go to the kernel's platform keyring, which is not used for module
  signatures, and without a MOK nothing else can be trusted. `zeta kernel list` says so.
- `kernel/zeta.config`'s MOK-related options (`INTEGRITY_MACHINE_KEYRING`, and the comment about
  MokManager) are reworded: they stay harmless, but no longer look needed.
- **Bootloader.** This chain needs GRUB. With Zeta's systemd-boot option, Secure Boot setup and
  Fortnite are not offered (the installer says why). Same rule as kernel-zeta today.

### Fortnite boot

Firmware → CachyOS-signed systemd-boot (CachyOS EAC CA in db) → linux-cachyos-eac (CachyOS) →
CachyOS-signed modules.

- systemd-boot is installed in its own directory on the ESP (`EFI/cachyos-eac/`), with its own
  firmware boot entry "Zeta Fortnite" (efibootmgr). It never replaces the normal boot entry.
  systemd-boot reads its configuration from the ESP root whatever its own directory:
  `/boot/efi/loader/loader.conf` and `/boot/efi/loader/entries/zeta-fortnite.conf`. With GRUB,
  nothing else uses those paths on a Zeta ESP, and Zeta's `/boot` partition is not typed
  XBOOTLDR (type 8300), so GRUB's BLS entries never show in that menu.
- `zeta fortnite` sets `BootNext` to that entry and reboots: one boot only, the next reboot is
  the normal system.
- systemd-boot cannot read the root filesystem, so the EAC kernel and its initramfs are copied to
  the ESP (`<machine-id>/linux-cachyos-eac/`, about 40 MiB; Zeta's ESP is 600 MiB with GRUB). A
  kernel-install plugin refreshes the copy whenever the EAC kernel or its initramfs changes.
- The initramfs is built on the machine with dracut, as for every kernel. It is not signed; the
  kernel's EFI stub measures it into PCR 9 when systemd-boot hands it over (LoadFile2), as on
  CachyOS, which builds it locally with mkinitcpio. The builder checks the measurement in the
  manual OVMF test (`systemd-analyze pcrs` / the TPM event log).
- **How the EAC kernel appears to dnf and GRUB (call).** `kernel-cachyos-eac` is one package
  upgraded in place, like the pacman package: not installonly, does not provide `kernel`, and
  does not run `kernel-install add`. So no BLS entry is written and GRUB never shows it, and
  `UPDATEDEFAULT` cannot make it the default. Its scriptlets only build the initramfs (dracut)
  and refresh the ESP copy (one copy, about 40 MiB).
- The entry's command line is the running system's (minus `BOOT_IMAGE=` and `initrd=`) plus
  CachyOS's EAC options, verbatim: `lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf
  iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1`.
  SELinux (Fedora) is added to the `lsm=` list after `integrity`, so Zeta's policy still loads.
- `loader/loader.conf` of that systemd-boot has the EAC entry as default and no menu timeout.

### Packages from CachyOS (the EAC side)

Zeta repackages, without changing a byte of the signed files:

| Zeta RPM | From CachyOS (pacman) |
|---|---|
| `kernel-cachyos-eac` | `linux-cachyos-eac` (x86_64_v3 repository) |
| `kernel-cachyos-eac-nvidia-open` | `linux-cachyos-eac-nvidia-open` |
| `kernel-cachyos-eac-nvidia-580xx` | `linux-cachyos-eac-nvidia-580xx` |
| `kernel-cachyos-eac-zfs` | `linux-cachyos-eac-zfs` |
| `kernel-cachyos-eac-r8125` | `linux-cachyos-eac-r8125` |
| `systemd-boot-cachyos-signed` | `systemd-boot-cachyos-signed` (x86_64 repository) |
| `cachyos-eac-ca` | `cachyos-eac-signing-key` (the CA certificate only) |

- The pacman packages are downloaded from CachyOS's mirror and their signatures checked with
  CachyOS's packager keys (`cachyos-keyring`, fingerprints pinned in the repository) before
  anything is unpacked. A bad or missing signature stops the pipeline.
- Then: `sbverify --cert <CachyOS EAC CA>` on the kernel and on systemd-boot; every module's
  signer is checked (`modinfo -F signer`) against the EAC kernel's built-in key.
- Files land at the same paths as in the pacman packages (`/usr/lib/modules/<kver>/…`). Each RPM
  requires the matching `kernel-cachyos-eac` version. The CachyOS licence files are kept.
- The CachyOS EAC CA certificate is also pinned in the Zeta repository (its SHA-256); a change
  stops the pipeline and asks the owner.

### NVIDIA and ZFS (both kernels)

- **kernel-zeta** builds them in its own spec, as CachyOS's spec already allows (`_build_nv`),
  extended:
  - `kernel-zeta-nvidia-open`: NVIDIA's open modules (Turing and newer), source tarball from
    NVIDIA's `open-gpu-kernel-modules` at the version RPM Fusion ships for
    `xorg-x11-drv-nvidia`.
  - `kernel-zeta-nvidia-580xx`: the 580xx proprietary modules (Maxwell, Pascal, Volta), from
    RPM Fusion's `xorg-x11-drv-nvidia-580xx-kmodsrc` at the version RPM Fusion ships.
  - `kernel-zeta-zfs`: OpenZFS modules from the release tarball at the version of the OpenZFS
    Fedora repository's `zfs`.
  - All signed with the kernel's build key. They provide what RPM Fusion's and OpenZFS's
    userspace packages require (`nvidia-kmod`, `zfs-kmod`), and conflict with `akmod-nvidia`
    and `zfs-dkms`, which would need a MOK.
- `kernel/bump.py` also follows these three versions; any change raises the Zeta build number.
- **Keeping userspace in step (call).** Repositories move on their own schedule, so a plain
  `dnf upgrade` could move `xorg-x11-drv-nvidia` or `zfs` past the installed modules. Zeta holds
  them with dnf's versionlock: the versions of the newest published Zeta set (kernel-zeta and
  EAC). `zeta update` raises the lock once a matching set is published, then upgrades. The lock
  covers the NVIDIA userspace packages (main, 580xx, their libs and `-cuda` parts) and `zfs`,
  `libzfs*`. Older installed kernel-zeta versions may then have older modules than userspace,
  as with RPM Fusion's kmods; the newest kernel always matches.
- On 13 December 2026 the versions match on both sides: NVIDIA 620.85.02, 580xx 580.196.07,
  ZFS 2.4.5 (RPM Fusion / OpenZFS for Fedora 45, and CachyOS).
- **Version gate (both kernels).** The kernel-zeta and EAC module versions must equal the
  userspace versions in RPM Fusion and the OpenZFS repository when published. A mismatch holds
  the publication (same rule as the owner's "block publication" decision), retried every run.
  This replaces `kernel/modules-gate.sh` for kernel-zeta (the modules are now built in the spec).
- Users install the userspace driver (`xorg-x11-drv-nvidia` or `-580xx`, `zfs`) and the matching
  kernel subpackages; the installer and `zeta` pick open vs 580xx from the GPU's PCI ID with the
  list RPM Fusion ships (`nvidia-kmod-noopen-pciids.txt`).

### Commands

- **`zeta secureboot`**: shows the state (Secure Boot on/off, Setup Mode, which keys are in
  PK/KEK/db, MOKs). **`zeta secureboot setup`**: needs Setup Mode; backs up, generates the own
  keys, enrolls as in the table, then tells the user to turn Secure Boot on in the BIOS. If the
  firmware is not in Setup Mode it explains how to get there (`systemctl reboot
  --firmware-setup`) and changes nothing. If MOKs are enrolled it lists them and explains how to
  remove them (`mokutil --delete`); it does not delete them itself.
- **`zeta fortnite setup`**: installs the EAC packages matching the GPU and ZFS use, copies the
  kernel to the ESP, writes the systemd-boot entry and the firmware boot entry.
  **`zeta fortnite`**: checks the requirements (below), then sets `BootNext` and reboots after a
  confirmation. **`zeta fortnite status`**: the checks only.
- Checks, each with a plain-English fix: Secure Boot on; the CachyOS EAC CA in db; no MOK; TPM 2.0 present (`/sys/class/tpm/tpm0`, version 2); IOMMU on in
  the firmware (`/sys/class/iommu` not empty); GRUB bootloader; EAC packages installed and the
  ESP copy current.
- `zeta kernel zeta` no longer touches MOK: under Secure Boot it needs the Zeta certificate in db
  (else it points to `zeta secureboot setup` and keeps the Fedora kernel as default).

### Installer

- New step after the packages, only with GRUB: if the firmware is in Setup Mode, the installer
  enrolls the keys (as `zeta secureboot setup`) and tells the user to turn Secure Boot on at
  the first reboot. If not, it says Secure Boot can be set up later with `zeta secureboot
  setup`, and how.
- The MOK request, the MOK password, akmods/DKMS key generation and the MOK notice are removed.
- Default kernel: kernel-zeta when Secure Boot is off, or on with the Zeta certificate in db;
  else the Fedora kernel, and `zeta-kernel-default.service` switches once the certificate is in
  db (same service, new condition).
- **Kernel question (owner's decision).** A new choice, first in the list when the CPU supports
  x86-64-v3 and the bootloader is GRUB: `zeta-eac`, "Zeta + Fortnite (CachyOS EAC)". It installs
  kernel-zeta as the everyday kernel, exactly as `zeta`, plus the Fortnite side: the EAC packages
  matching the GPU and ZFS use, the ESP copy, the systemd-boot entry and the firmware boot entry
  (what `zeta fortnite setup` does). `zeta` (without Fortnite) stays the default choice.
  - If the firmware was in Setup Mode, the keys are enrolled during the install and Fortnite works
    once Secure Boot is turned on. If not, everything is installed and the last screen says to run
    `zeta secureboot setup` (after putting the BIOS in Setup Mode) before `zeta fortnite`.
  - Recorded in the state as `kernel: "zeta"` plus `fortnite: true`; `zeta kernel` keeps managing
    the everyday kernel only.
- With the plain `zeta` choice, Fortnite is not set up; the last screen mentions
  `zeta fortnite setup`.

### CI

- `kernel.yml` keeps building kernel-zeta, now with its NVIDIA and ZFS subpackages; the boot test
  also loads `zfs` and `nvidia` (no GPU: `modprobe` of the module only checks the signature and
  symbols; the open module may refuse to bind with no GPU, which is fine) under
  `module.sig_enforce=1`.
- New workflow `eac.yml`, same structure: watch CachyOS's mirror for `linux-cachyos-eac`; verify
  (pacman signatures, sbverify, module signers, pinned CA); repackage; boot test in QEMU (the EAC
  kernel boots with `module.sig_enforce=1` and the EAC options); version gate; publish to the
  same dnf repository.
- Secure Boot itself is tested once by hand before the first release, in an OVMF VM: Setup Mode,
  `zeta secureboot setup`, normal boot with kernel-zeta, `zeta fortnite` boot, `zeta fortnite
  status` all green. Repeated whenever a key, the enrolment code or a boot entry changes.

- TPM-bound secrets: the installer does not offer disk encryption, so nothing Zeta sets up is
  sealed to PCR 7. `zeta secureboot setup` still warns if `systemd-cryptenroll` TPM2 slots exist
  (new keys change PCR 7, so those slots would stop unlocking). ZFS as root filesystem is not
  offered by the installer; it is out of scope for the Fortnite session.

## Decided with the owner after the builder check

- **Licences.** The owner accepts publishing prebuilt ZFS (CDDL) and NVIDIA 580xx (proprietary)
  modules, for both kernels, from the Zeta repository, as CachyOS, Ubuntu (ZFS) and RPM Fusion
  (NVIDIA) do. Licence files ship in each package.
- **Installer kernel choice:** "Zeta + Fortnite (CachyOS EAC)" installs kernel-zeta for every day
  and the EAC kernel ready for `zeta fortnite` (not EAC every day).
- **Old NVIDIA cards** (Maxwell, Pascal, Volta) are kept: 580xx on both kernels.

## Later (not in this work)

- Ask Epic (linux-gaming@epicgames.com) to add the Zeta key to the well-known list; then the
  Zeta kernel itself could run Fortnite, and the EAC kernel becomes optional.
- The installer's Applications checklist offers the Epic Games Launcher.

## Left to the builder

- The exact Microsoft certificate files and their fingerprints (sbctl's bundled set is the
  reference).
- How the pacman packages are unpacked in CI (`bsdtar`/`zstd` is enough; no pacman needed).
- The kernel-install plugin for the ESP copy.
- How the GPU's PCI ID is read and matched.
