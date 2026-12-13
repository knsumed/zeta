# kernel-zeta: design

> Secure Boot (MOK), NVIDIA/ZFS and the default-kernel rule are superseded by
> `2026-12-13-secure-boot-fortnite-design.md`.

Date: 2026-12-12. Status: approach and open questions settled with the owner; awaiting approval of this document.

## Intent

Zeta gets its own kernel, `kernel-zeta`: the CachyOS kernel, tuned for a responsive desktop,
signed with a Zeta key so that it boots with Secure Boot on, and the default choice in the
installer. It is for the project owner and advanced users. It follows CachyOS: each new
CachyOS kernel release becomes a `kernel-zeta` release, built, signed, boot-tested and
published without anyone's hands on it.

## Goals

- A responsive desktop under load (compiling, gaming) on hardware from 2013 onwards.
- Boots with Secure Boot on, after a one-time key confirmation at first boot.
- Updates arrive through plain `dnf upgrade` / `zeta update`, like any Fedora kernel.
- A release that does not boot in a VM is never published.
- NVIDIA (akmod) and ZFS (DKMS) work with it, Secure Boot included.

## Non-goals

- Per-machine builds (`-march=native`, localmodconfig).
- Kernels for CPUs without x86-64-v3; those machines keep the Fedora kernel.
- A real-time or server variant.
- Replacing Fedora's other kernel choices: Fedora standard, LTS, CachyOS and Xanmod stay.

## Anti-goals (a failure even if it builds)

- A machine that no longer boots after an update, with no older kernel left to pick.
- A private signing key that ends up in the repository, a build log or an RPM.
- An installer that sets kernel-zeta as default on a CPU that cannot run it.
- Secure Boot silently turned off, or the user told to turn it off.

## Decisions taken with the owner (the 20 questions)

| # | Question | Decision |
| --- | --- | --- |
| 1 | Purpose | Responsive desktop |
| 2 | Base | CachyOS kernel and patches |
| 3 | Branch | Latest stable |
| 4 | Where built | GitHub Actions (chosen over COPR because COPR cannot hold a signing key) |
| 5 | Scheduler | BORE, plus sched-ext (`SCHED_CLASS_EXT`) |
| 6 | Tick | 1000 Hz |
| 7 | Preemption | `PREEMPT_DYNAMIC`, full by default (`preempt=` can change it at boot) |
| 8 | ISA | x86-64-v3 |
| 9 | Compiler | Clang + ThinLTO |
| 10 | Extra patches | TCP BBRv3 as the default congestion control; memory tuning (le9 working-set protection, MGLRU on) |
| 11 | Hardware | Every driver (full modular config) |
| 12 | Out-of-tree modules | NVIDIA open through akmod, ZFS |
| 13 | Secure Boot | Signed with a Zeta key, enrolled through MOK by the installer |
| 14 | CPU mitigations | On |
| 15 | Hardening | As Fedora |
| 16 | Name | Package `kernel-zeta`, `uname -r` = `<ver>-<rel>.zeta.fc45.x86_64` |
| 17 | Installer | Default kernel choice |
| 18 | Cadence | Follow CachyOS kernel releases |
| 19 | Boot logo | The scythe replaces Tux |
| 20 | Tests | QEMU boot test in CI before publishing |

## Approaches considered

- **A. GitHub Actions builds, signs, tests and publishes (chosen).** The signing keys live in
  GitHub Actions secrets. RPMs go to GitHub Releases (no quota like Git LFS), the dnf
  repository metadata to GitHub Pages. Allows Secure Boot and a boot test that gates
  publishing. Cost: a full ThinLTO build takes 2-4 h on the free runners (6 h job limit).
- B. COPR, unsigned. Simplest, but Secure Boot must be off and the boot test cannot gate it.
- C. COPR, then re-sign in Actions. Fragile: unpack, sign, repack every release.

## The how

### Source and spec

- The spec is a fork of CachyOS's Fedora spec `kernel-cachyos-lto.spec`
  (github.com/CachyOS/copr-linux-cachyos, `sources/kernel-cachyos-bore/`). It already does
  most of what is decided: source tarball from github.com/CachyOS/linux tags
  `cachyos-X.Y.Z-N`, CachyOS's config, BORE patch, Clang + ThinLTO, `dkms-clang.patch`
  (out-of-tree modules build with the same compiler), HZ and ISA macros, Fedora-style
  `-core`, `-modules`, `-devel` subpackages with `kernel-install` and dracut scriptlets,
  SELinux in `CONFIG_LSM`.
- It lives in the zeta repository: `kernel/kernel-zeta.spec`, `kernel/zeta.config` (the
  `scripts/config` changes below, kept apart so they are easy to read), `kernel/logo/`.
- Name `kernel-zeta`; release tag `.zeta` so `uname -r` reads `….zeta.fc45.x86_64`.
  It must still provide `installonlypkg(kernel)` so dnf keeps several kernels side by side,
  as Fedora does (3 by default).
- The `nvidia-open` subpackage of the CachyOS spec stays off: NVIDIA comes from akmod (below).

### Configuration on top of CachyOS's

- `SCHED_BORE`, `SCHED_CLASS_EXT` on.
- `HZ_1000`, `X86_64_VERSION=3`, `LTO_CLANG_THIN`.
- `PREEMPT_DYNAMIC` on with `PREEMPT` (full) as the default model.
- `TCP_CONG_BBR` built in and `DEFAULT_BBR`. The builder checks that the CachyOS tree carries
  BBRv3 (it ships in CachyOS's base patch set); if not, the BBRv3 patch from
  CachyOS/kernel-patches is added.
- MGLRU built in and enabled by default (`LRU_GEN`, `LRU_GEN_ENABLED`); le9 working-set
  protection on if the CachyOS tree has it, otherwise the le9 patch from CachyOS/kernel-patches.
- Mitigations at the kernel default (on).
- Hardening as Fedora: same `CONFIG_LSM` list; the kernel locks itself down
  (integrity) when booted with Secure Boot on, as Fedora's does. The builder checks which
  option gives that on this tree.
- `MODULE_SIG` on, all in-tree modules signed during the build with the build's own
  throw-away key (as Fedora and CachyOS do), so lockdown accepts them.
- `CONFIG_LOGO` with the scythe: `kernel/logo/logo_zeta_clut224.ppm` replaces
  `drivers/video/logo/logo_linux_clut224.ppm`, generated from the same scythe as the
  boot splash (black and white, 224-colour PPM, about 80×80). Shown on the framebuffer
  console when the Plymouth splash is off.

### Keys

Two keys, generated once, private parts only in GitHub Actions secrets:

1. **Secure Boot key** (X.509, RSA 2048, long validity, CN "Zeta Secure Boot"): signs `vmlinuz`
   with `sbsign` during the build. The public certificate `kernel/keys/zeta-secureboot.der` is
   committed and shipped in the `zeta-release`-style package below.
2. **RPM key** (GPG): signs every RPM; dnf checks it (`gpgcheck=1`). Public key committed as
   `kernel/keys/RPM-GPG-KEY-zeta`.

Owner's decision: the keys are made on the owner's own computer by a script from the repository,
`kernel/keys/make-keys.sh`, which generates both, uploads the private parts with
`gh secret set`, writes the public parts into `kernel/keys/`, and never sends the private parts
anywhere else. The owner keeps an offline backup of both private keys; losing the Secure Boot key means a new
MOK enrolment on every machine.

### Repository and package

- dnf repository file `/etc/yum.repos.d/zeta-kernel.repo`, `baseurl` on GitHub Pages
  (`https://knsumed.github.io/zeta/repo/kernel/fedora-$releasever-x86_64/`), `gpgcheck=1`,
  `repo_gpgcheck=0`, `gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-zeta`.
- The metadata is made with `createrepo_c --baseurl` pointing at the GitHub Release that holds
  the RPMs, so Pages only carries a few MB of XML.
- The repo file, the GPG key and the Secure Boot certificate are written by the installer and
  `zeta kernel`, not packaged (Zeta has no release package of its own yet).
- One release tag per build, e.g. `kernel-7.3.8-1.zeta`. Old Releases are kept for
  the last 3 versions and deleted after, matching dnf's installonly limit.

### CI pipeline (`.github/workflows/kernel.yml`)

1. **Watch** (cron every 6 h, and by hand): compare the newest `cachyos-X.Y.Z-N` tag of
   github.com/CachyOS/linux (latest stable branch) with the version in the spec. If newer,
   bump `_basekver`, `_stablekver`, `_cachyos_release`, commit to `main`, and go on.
2. **Build** in a `fedora:45` container on `ubuntu-latest` (free disk space first): `rpmbuild`
   with the secrets mounted as files outside the source tree; `sbsign` signs `vmlinuz` in
   `%install`; `rpmsign` signs the RPMs. Logs must never print a key.
3. **Verify**: `sbverify --cert zeta-secureboot.der vmlinuz`; `rpm -K` on every RPM.
4. **Boot test**: install the RPMs into a minimal Fedora 45 image, boot it in QEMU with KVM and
   `-cpu host`, wait for a marker on the serial console (a unit that prints it once
   `multi-user.target` is reached), 10 min timeout. Also load one module (`modprobe tcp_bbr`
   is built in, so e.g. `modprobe btrfs`) to prove signed modules load.
5. **Modules gate**: build `zfs-dkms` (OpenZFS repository) and `akmod-nvidia` (RPM Fusion)
   against the new kernel in the same container. If either fails, the release is held for
   everyone and the workflow retries on each later run (owner's decision: a few days' delay
   beats a system without its ZFS pools or its display).
6. **Publish** only if 2-5 passed: create the GitHub Release with the RPMs, regenerate the
   repository metadata, push it to `gh-pages`, prune old Releases.

If a step fails, nothing is published and the workflow run is red; GitHub mails the owner.

### Installer

- `KERNELS` gains `zeta` first: `("Zeta (CachyOS, signed, x86-64-v3)", ["kernel-zeta"], repo)`.
  The config tuple's third field becomes a source: a COPR name or the Zeta repository.
- Default kernel = `zeta` when the CPU supports x86-64-v3 (checked from the live system with
  `ld.so --help`, which lists the supported levels), else `fedora`, and the list says why.
- Before the dnf install: write the repo file and GPG key, import the key.
- After the install, if Secure Boot is on: `mokutil --import` the Zeta certificate **and** the
  akmods/DKMS keys (generated in the new system with `kmodgenca -a` and `dkms` 's own
  `mok.key`), all in one request, so the user confirms once. The one-time MOK password is
  digits only (MokManager reads a US keyboard; digits are in the same place on most layouts),
  shown on the installer's last screen and written to the install log.
- The Fedora kernel is always installed too, as a fallback in the boot menu.

### `zeta kernel`

- `zeta` added to the list; installing it writes the repo file and key if missing.
- The Secure Boot refusal no longer applies to `zeta` when the Zeta certificate is enrolled
  (`mokutil --test-key`); if it is not enrolled, `zeta kernel zeta` imports it and says a
  reboot with confirmation is needed before booting the new kernel.
- `zeta kernel list` shows `*` on zeta when it is the default.

### NVIDIA and ZFS

- NVIDIA: `akmod-nvidia` from RPM Fusion; it builds with Clang through `dkms-clang.patch`
  and is signed with the akmods key enrolled above.
- ZFS: `zfs` from the OpenZFS Fedora repository (`zfs-dkms`), signed with the DKMS key.
- Both are installed by the user (later: the installer's application checklist), not by
  default. `kernel-zeta-devel` must be installed with the kernel so they can build.

## Calls made after the builder check (the owner can overrule any)

- **Fedora releases.** One build per supported Fedora release, as parallel jobs (each under the
  6 h limit). The list lives in one file, `kernel/releases`; today it is `45`. When Fedora 46
  ships, adding `46` there is all it takes; until then the installer installs Fedora 45 only.
- **Version scheme.** `Release: <CachyOS -N>.<Zeta build>.zeta%{?dist}`, e.g.
  `7.3.8-1.2.zeta.fc45`. The Zeta build counter is reset to 1 on each new CachyOS tag and
  raised by any change under `kernel/`; a push touching `kernel/` also starts the pipeline.
- **GitHub Pages** already serves the site from the `gh-pages` branch. The repository goes
  under `repo/` there, next to the site files, and publishing only touches `repo/`.
- **Default kernel until the key is confirmed.** The installer leaves the Fedora kernel as the
  default. A first-boot unit, `zeta-kernel-default.service`, makes kernel-zeta the default
  once `mokutil --test-key` says the Zeta key is enrolled (or Secure Boot is off), then disables
  itself. If the confirmation was missed, the system still boots and `zeta kernel zeta`
  explains how to request it again. `zeta kernel zeta` uses the same rule.
- **Secure Boot in CI.** The gate is a plain QEMU boot plus `sbverify`. A full Secure Boot boot
  (OVMF with shim and the enrolled key) is run once by hand before the first release and again
  whenever the key or the signing step changes.
- **`main` is not protected**, so the version bump is committed by the workflow directly.

## Left to the builder

- The exact CI layout (one workflow or several jobs), runner disk clean-up, caching.
- How the test image for QEMU is made (dnf `--installroot` into a disk image is fine).
- The PPM conversion of the scythe.
- Whether le9 and BBRv3 are already in the CachyOS tree (check, then patch only if missing).
- Commit messages and the bump script.
