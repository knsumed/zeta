# Secure Boot without MOK and Fortnite (CachyOS EAC) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Zeta boots kernel-zeta under Secure Boot with no MOK (keys in the firmware db), ships NVIDIA (open + 580xx) and ZFS prebuilt for both kernel-zeta and the CachyOS EAC kernel, and `zeta fortnite` boots the EAC kernel once for Fortnite; the installer offers "Zeta + Fortnite (CachyOS EAC)".

**Architecture:** Kernel side: kernel-zeta's spec builds signed NVIDIA/ZFS subpackages at the userspace versions of RPM Fusion/OpenZFS; a new `eac/` pipeline repackages CachyOS's signed EAC packages into RPMs after verifying them. Machine side: two new modules, `secureboot.py` (firmware keys) and `fortnite.py` (EAC boot), used by both the installer and the `zeta` command; MOK code is removed.

**Tech Stack:** Python 3 (installer, Textual TUI, pytest), bash, rpm spec, GitHub Actions, efitools/openssl/sbsigntools/efibootmgr/mokutil, systemd-boot, dracut.

**Spec:** `docs/superpowers/specs/2026-12-13-secure-boot-fortnite-design.md` (amends `docs/superpowers/specs/2026-12-12-kernel-zeta-design.md`).

## Global Constraints

- Everything user-facing and in the repo is English; the owner speaks French (chat only).
- No MOK anywhere: no `mokutil --import`, no MokManager password, no akmods/DKMS key generation.
- Private keys: the owner's never on a machine or in logs; the machine's own PK/KEK private keys only in `/var/lib/zeta/secureboot/`, mode 0600.
- A CachyOS-signed file is never modified; it is verified before it is published.
- Secure Boot setup, Fortnite and kernel-zeta all require the GRUB bootloader and an x86-64-v3 CPU.
- Versions on 13 December 2026: NVIDIA 620.85.02, 580xx 580.196.07, ZFS 2.4.5, CachyOS EAC 7.3.8-1 (v3 repo).
- EAC kernel command line additions, verbatim: `lockdown=integrity lsm=landlock,lockdown,yama,integrity,selinux,bpf iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1`.
- Enrolment order: dbx, db, KEK, PK (PK last).
- Tests: `cd installer && python3 -m pytest -q`; tests needing rpm/rpmbuild/createrepo skip on the host and run in `registry.fedoraproject.org/fedora:45` (as in `tests/test_kernel_scripts.py`).
- Commits: identity `tfemdev`, message ends with the session's Co-Authored-By / Claude-Session lines; branch `kernel-zeta`; push after each task.

## Review Focus

1. Firmware only half in Setup Mode (PK empty but SetupMode=0, or KEK present) → `zeta secureboot setup` writes nothing and explains. (Task 5 test `test_setup_refuses_unless_setup_mode`.)
2. An `efi-updatevar` failure midway → stops before PK, keeps the backup, says Secure Boot is still off and nothing is lost. (Task 5 test `test_enrolment_stops_before_pk_on_failure`.)
3. GPU detection: no NVIDIA, NVIDIA in RPM Fusion's no-open list (→ 580xx), hybrid Intel+NVIDIA laptop (→ NVIDIA side decides). (Task 7 test `test_gpu_choice`.)
4. ESP not mounted at `/boot/efi` or with less than 100 MiB free → `zeta fortnite setup` refuses with the reason. (Task 7 test `test_setup_refuses_small_or_missing_esp`.)
5. `versions.json` missing (first run, offline) or EAC lagging kernel-zeta → `zeta update` leaves the lock as it is and still updates the rest. (Task 8 test `test_lock_unchanged_when_sets_differ_or_missing`.)

---

### Task 1: Follow the userspace driver versions in bump.py

**Files:**
- Create: `kernel/userspace-versions.sh`
- Modify: `kernel/bump.py`, `kernel/kernel-zeta.spec` (three new macros)
- Test: `installer/tests/test_kernel_bump.py`, `installer/tests/test_kernel_scripts.py`

**Interfaces:**
- Produces: spec macros `%define _nv_ver` (replaces the existing per-Fedora `_nv_ver 580.119.02` lines and `_nv_old`), `%define _nv580_ver`, `%define _zfs_ver` (values above), each defined once at top level; `bump.set_modules(spec_text: str, versions: dict) -> str` (keys `nvidia`, `nvidia-580xx`, `zfs`); CLI flag `--modules nvidia=X,nvidia-580xx=Y,zfs=Z`; `userspace-versions.sh REL` prints that same `k=v,k=v,k=v` string (runs in a fedora:REL container: installs the RPM Fusion and OpenZFS release packages, `dnf repoquery --latest-limit 1` of `xorg-x11-drv-nvidia`, `xorg-x11-drv-nvidia-580xx`, `zfs`).

- [ ] **Step 1: failing tests** — `test_set_modules_changes_versions_and_counts_as_a_change`: on a spec with the three macros, `set_modules(..., {"nvidia": "620.90.01", ...})` sets them; `main([spec, "--tag", same_tag, "--modules", "nvidia=620.90.01,nvidia-580xx=580.196.07,zfs=2.4.5"])` prints `changed 7.3.8-1.N+1` (the macros are in the inputs hash, unlike the version macros); same versions again print `unchanged`. `test_userspace_versions_script_prints_three_keys`: the script contains `xorg-x11-drv-nvidia-580xx`, `zfs-release`, `repoquery` and prints `nvidia=` `nvidia-580xx=` `zfs=`.
- [ ] **Step 2:** run `python3 -m pytest -q tests/test_kernel_bump.py tests/test_kernel_scripts.py` → the two new tests FAIL.
- [ ] **Step 3:** implement `set_modules` and `--modules` in `kernel/bump.py` (the three macros stay inside the inputs hash, so a change raises the Zeta build through the existing `_zeta_inputs` rule); add the macros to the spec; write `userspace-versions.sh` (reuse the zfs-release name lookup from `kernel/modules-gate.sh`).
- [ ] **Step 4:** tests PASS; run the script once in fedora:45 → `nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5`.
- [ ] **Step 5:** commit "kernel: follow RPM Fusion's NVIDIA and OpenZFS versions".

### Task 2: NVIDIA and ZFS subpackages of kernel-zeta, and the version gate

**Files:**
- Modify: `kernel/kernel-zeta.spec`, `kernel/zeta.config`, `kernel/boot-test.sh`, `.github/workflows/kernel.yml`, `kernel/publish.sh`
- Create: `kernel/version-gate.sh`
- Delete: `kernel/modules-gate.sh` (and its tests, replaced)
- Test: `installer/tests/test_kernel_scripts.py`

**Interfaces:**
- Consumes: Task 1 macros and `userspace-versions.sh`.
- Produces: RPMs `kernel-zeta-nvidia-open`, `kernel-zeta-nvidia-580xx`, `kernel-zeta-zfs` (each `Requires: kernel-zeta-core = %{version}-%{release}`); `version-gate.sh RPMDIR "k=v,…"` exits 0 only if every module RPM's version (RPM tag `%{VERSION}` of the module package's `Provides: nvidia-kmod`/`zfs-kmod`) equals the userspace value; `publish.sh` also writes `versions.json` next to `repodata/`: `{"zeta": {"kernel": VR, "nvidia": X, "nvidia-580xx": Y, "zfs": Z}}`, keeping an existing `"eac"` key.

- [ ] **Step 1: failing tests**
  - `test_spec_builds_signed_nvidia_and_zfs_subpackages`: spec has `%package nvidia-open`, `%package nvidia-580xx`, `%package zfs`; `Provides: nvidia-kmod = 3:%{_nv_ver}` on nvidia-open, `Provides: nvidia-kmod = 3:%{_nv580_ver}` on 580xx (RPM Fusion's epoch is 3), `Provides: zfs-kmod = %{_zfs_ver}`; `Conflicts: akmod-nvidia`, `Conflicts: zfs-dkms`; `Source10` is NVIDIA's `open-gpu-kernel-modules/archive/%{_nv_ver}`, `Source11` contains `xorg-x11-drv-nvidia-580xx-kmodsrc`, `Source12` is OpenZFS's `zfs-%{_zfs_ver}.tar.gz` release; modules are installed before the `modules_install` signing step so `MODULE_SIG_ALL` signs them (assert the install lines come before the sign/strip section, the way the existing nvidia block does); `_build_nv` no longer exists.
  - `test_zeta_config_no_longer_mentions_mokmanager`: `MokManager` not in `kernel/zeta.config`.
  - `test_boot_test_loads_zfs_and_nvidia`: `boot-test.sh` modprobes `zfs` and tries `nvidia` (prints `nvidia=ok|nogpu|fail`; `nogpu` = module refused with `No such device`, accepted) and still requires `ZETA-BOOT-OK`.
  - `test_version_gate` (fedora container): fake RPMs built with rpmbuild providing `nvidia-kmod = 3:620.85.02` and `zfs-kmod = 2.4.5` → exit 0 with matching string, exit 1 naming the mismatch otherwise.
  - `test_publish_writes_versions_json_and_keeps_eac` (fedora container).
  - `test_kernel_workflow_gates_versions`: `kernel.yml` has no `modules-gate`, runs `userspace-versions.sh`, passes `--modules` to bump.py, and the publish job needs a `version-gate` step.
- [ ] **Step 2:** run them → FAIL.
- [ ] **Step 3:** implement. The spec already has a CachyOS `nvidia-open` block behind `%if %{_build_nv}` (Source10, Patch10, build at ~line 223, install at ~line 362, `%package nvidia-open` at ~line 522), switched off: remove the `_build_nv` switch so it is always built, fix its Provides/Conflicts as tested, and add the 580xx and zfs blocks beside it in the same shape. NVIDIA open: build from `kernel-open/` with the kernel's LLVM toolchain (`make … LLVM=1`, as kernel-zeta itself). 580xx: build `kernel/` of the kmodsrc tarball the same way (the `LD=ld.lld` fragment from the devel Makefile already handles NVIDIA's `LD=ld`; reuse it by building against the in-tree build dir). ZFS: `./configure --with-linux=… --with-linux-obj=…`, `make -C module`. Licence files of each go to `%license`. Reword the keyring comment in `zeta.config`. Drop `modules-gate.sh`.
- [ ] **Step 4:** tests PASS (host + fedora container); actionlint clean on `kernel.yml`.
- [ ] **Step 5:** full local build in fedora:45 (as before: `scratchpad/build-local.sh` with a test key) → the three subpackages exist; `version-gate.sh` passes against `userspace-versions.sh 45`; `boot-test.sh` → `ZETA-BOOT-OK … zfs=ok nvidia=nogpu`; `modinfo -F signer` of `nvidia.ko`, `zfs.ko` = the kernel's build key.
- [ ] **Step 6:** commit "kernel-zeta: NVIDIA open, 580xx and ZFS built and signed with the kernel".

### Task 3: Repackage and verify CachyOS's EAC packages

**Files:**
- Create: `eac/fetch.py`, `eac/verify.sh`, `eac/kernel-cachyos-eac.spec`, `eac/zeta-eac-sync`, `eac/pins.json`, `eac/cachyos-eac-ca.der`
- Test: `installer/tests/test_eac.py`

**Interfaces:**
- Produces:
  - `fetch.py`: `parse_index(html: str) -> dict[str, list[tuple[str, str]]]` (package name → `(version, filename)`); `newest_complete(v3_index, x86_index) -> dict | None` = the newest `linux-cachyos-eac` version for which `linux-cachyos-eac`, `-nvidia-open`, `-nvidia-580xx`, `-zfs`, `-r8125` all exist in the v3 index, plus the newest `systemd-boot-cachyos-signed` and `cachyos-eac-signing-key` from the x86_64 index; CLI `fetch.py OUTDIR` downloads them and their `.sig` files and prints `eac=VER-REL`.
  - `verify.sh DIR`: `gpg --verify` each package with the keys pinned in `pins.json` (`"packager_fingerprints"`), unpacks into `DIR/root-<pkg>/` (`bsdtar`), checks `sha256(cachyos-eac-ca.der)` == `pins.json["eac_ca_sha256"]` and equals the CA inside `cachyos-eac-signing-key`, `sbverify --cert` the kernel image and `systemd-bootx64.efi`, and `modinfo -F signer` of every `.ko*` equals the EAC kernel's built-in key name; exits 1 naming the first failure.
  - RPMs from the spec (binary repackaging, `%global debug_package %{nil}`, `%global __os_install_post %{nil}`, no strip, no build-id links): `kernel-cachyos-eac` (no `Provides: kernel`, not installonly; `Provides: cachyos-eac-uname-r = <kver>`), `kernel-cachyos-eac-nvidia-open` (`Provides: cachyos-eac-nvidia = 3:X`), `-nvidia-580xx` (`= 3:Y`), `-zfs` (`Provides: cachyos-eac-zfs = Z`), `-r8125`, `systemd-boot-cachyos-signed` (installs `/usr/lib/zeta/eac/systemd-bootx64.efi`), `cachyos-eac-ca` (`/usr/share/zeta/cachyos-eac-ca.der`). Versions of the module RPMs = the NVIDIA/ZFS version found in each package's module (`modinfo -F version`).
  - `zeta-eac-sync [KVER]` (installed as `/usr/lib/zeta/eac/zeta-eac-sync`, run by `%posttrans` of the kernel and the module RPMs): `dracut --force --kver KVER /usr/lib/modules/KVER/initramfs.img`; if `/boot/efi/loader/entries/zeta-fortnite.conf` exists, copies `vmlinuz` and the initramfs to `/boot/efi/<machine-id>/linux-cachyos-eac/` (atomic: copy to `.new`, then rename).
- [ ] **Step 1: failing tests** — `test_parse_index_and_newest_complete` (fixture HTML with 7.3.7-3 complete and 7.3.8-1 missing `-zfs` → picks 7.3.7-3; both complete → 7.3.8-1); `test_pins_are_set` (`pins.json` has non-empty `eac_ca_sha256` equal to the sha256 of `eac/cachyos-eac-ca.der`, and ≥1 fingerprint of 40 hex chars); `test_verify_rejects_a_changed_ca` and `test_verify_rejects_unsigned_module` (fedora container, fake tree: a CA with a different hash → exit 1 `CA`; a `.ko` without signature → exit 1 naming it); `test_eac_spec_is_not_a_kernel` (rpmspec in container: no `Provides: kernel`, no `installonlypkg`, the Provides above); `test_sync_writes_esp_only_when_set_up` (bash with a fake root via `ZETA_ROOT` env and a stub `dracut`).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** implement. Get the CachyOS EAC CA from `cachyos-eac-signing-key` (download it once, check it matches the CA the CachyOS wiki names, commit the DER and its sha256); the packager keys come from the `cachyos-keyring` package's keyring (pin the fingerprints that signed the current packages).
- [ ] **Step 4:** tests PASS; real run: `fetch.py` + `verify.sh` on today's mirror → `eac=7.3.8-1`, verify exit 0; `rpmbuild -bb` of the spec in fedora:45 produces the seven RPMs.
- [ ] **Step 5:** commit "eac: repackage CachyOS's EAC kernel after verifying every signature".

### Task 4: eac.yml workflow

**Files:**
- Create: `.github/workflows/eac.yml`
- Modify: `kernel/boot-test.sh` (EAC mode), `kernel/publish.sh` (`"eac"` key)
- Test: `installer/tests/test_kernel_scripts.py`

**Interfaces:**
- Consumes: Task 3 scripts and spec; Task 2 `version-gate.sh`, `publish.sh`; `userspace-versions.sh`.
- Produces: `boot-test.sh` honours `KERNEL_PKG=kernel-cachyos-eac` (finds the kver from `Provides: cachyos-eac-uname-r`) and `EXTRA_APPEND="<EAC options>"`; `versions.json["eac"] = {"kernel": VR, "nvidia": X, "nvidia-580xx": Y, "zfs": Z}`; release tags `eac-<ver>`.
- [ ] **Step 1: failing tests** — `test_eac_workflow_shape`: triggers cron `47 */6 * * *`, `workflow_dispatch`, push on `eac/**`; jobs `watch → build → verify, boot → gate → publish`; the publish job writes to the same `gh-pages` `repo/kernel/fedora-REL-x86_64/` with a draft-then-publish release like kernel.yml; boot step passes `EXTRA_APPEND` with the exact EAC options string. `test_boot_test_eac_mode`: the script reads `KERNEL_PKG` and `EXTRA_APPEND`.
- [ ] **Step 2:** FAIL. **Step 3:** implement (copy kernel.yml's structure; `watch` builds when no non-draft `eac-<ver>` release exists; gate compares `cachyos-eac-*` versions with `userspace-versions.sh`). **Step 4:** PASS + actionlint; local run of `boot-test.sh` with the Task 3 RPMs and the EAC options → `ZETA-BOOT-OK`. **Step 5:** commit "eac: build, verify, boot-test and publish the EAC kernel".

### Task 5: secureboot.py and `zeta secureboot`

**Files:**
- Create: `installer/zeta_installer/secureboot.py`, `installer/zeta_installer/certs/` (Microsoft KEK CA 2011, KEK 2K CA 2023, Windows PCA 2011, UEFI CA 2011, Windows UEFI CA 2023, UEFI CA 2023, Option ROM UEFI CA 2023; `SHA256SUMS`), copy of `cachyos-eac-ca.der`
- Modify: `installer/zeta_installer/tools.py` (register `secureboot`), `README.md`
- Test: `installer/tests/test_secureboot.py`

**Interfaces:**
- Consumes: `kernel_repo.sb_cert()`; `install.Cmd`, `install.Write`.
- Produces:
  - `EFIVARS = Path("/sys/firmware/efi/efivars")`, `KEYDIR = "/var/lib/zeta/secureboot"`, `CERTS = Path(__file__).parent / "certs"`.
  - `firmware(efivars: Path) -> dict` → `{"secure_boot": bool, "setup_mode": bool, "pk_empty": bool}` (efivar files: 4-byte attributes then data; `PK-8be4df61-93ca-11d2-aa0d-00e098032b8c` absent or empty = pk_empty).
  - `enrolled(sh) -> dict` → `{"PK": [cn…], "KEK": […], "db": […], "MOK": […]}` from `mokutil --pk/--kek/--db/--list-enrolled` (`CN=` of each `Subject:`).
  - `zeta_in_db(sh) -> bool` (CN `Zeta Secure Boot` in db); `eac_ca_in_db(sh) -> bool` (CN of the pinned CA in db).
  - `enrol_plan(date: str, r: str = "") -> list` of `Cmd`/`Write`: mkdir `{r}{KEYDIR}` 0700; backup `efi-readvar` to `{r}{KEYDIR}/backup-{date}/`; generate PK and KEK (openssl, RSA 2048, 7300 days, CN `Zeta machine PK` / `Zeta machine KEK`, private keys 0600); build `.esl` lists (`cert-to-efi-sig-list -g <owner-guid>`); db = Microsoft db certs + `dbDefault` if present + Zeta cert + CachyOS EAC CA; KEK = own KEK + Microsoft KEKs + `KEKDefault` if present; sign with `sign-efi-sig-list`; write with `efi-updatevar -f` in the order dbx (only if the current dbx is empty and `dbxDefault` exists), db, KEK, PK. Every write is a separate `Cmd`, PK last.
  - `luks_tpm_slots(sh) -> list[str]` (devices whose `cryptsetup luksDump` shows `systemd-tpm2`).
  - `secureboot_main(args, root=Path("/"), sh=None) -> int`: no args = status lines; `setup` = checks (UEFI, GRUB, Setup Mode, no MOK — else lists them with `mokutil --delete` advice and stops; warns on TPM2 LUKS slots and asks to confirm) then runs `enrol_plan`; `-y` skips confirmations. Messages tell the user to turn Secure Boot on in the BIOS at the next boot.
- [ ] **Step 1: failing tests** (`tests/test_secureboot.py`, fake efivars dir + FakeShell from test_tools):
  - `test_firmware_reads_efivars` (SecureBoot=1/SetupMode=0; SetupMode=1 + no PK).
  - `test_certs_match_pinned_fingerprints` (every file in `certs/` listed in `SHA256SUMS` and matching; the seven Microsoft names and the CachyOS CA present).
  - `test_enrol_plan_order_and_contents`: the `efi-updatevar` commands are `dbx?`, `db`, `KEK`, `PK` in that order; db list built from Microsoft certs + Zeta cert + CachyOS CA; private keys written 0600 under `KEYDIR`; no `mokutil --import` anywhere.
  - `test_setup_refuses_unless_setup_mode` (SetupMode=0 → exit 1, no efi-updatevar run, message names `systemctl reboot --firmware-setup`; SetupMode=0 with PK empty → same).
  - `test_enrolment_stops_before_pk_on_failure` (fake `efi-updatevar … KEK` returns 1 → PK never written, backup path printed, exit 1).
  - `test_setup_refuses_with_moks` (MOK list non-empty → lists them, exit 1).
  - `test_setup_warns_about_tpm_luks` (slot present, no `-y`, answer "n" → nothing written).
  - `test_zeta_secureboot_registered` (`tools.COMMANDS["secureboot"]`).
- [ ] **Step 2:** FAIL. **Step 3:** implement; fetch the Microsoft certificates from Microsoft's published URLs (sbctl's bundled set is the reference for which files and their hashes). **Step 4:** PASS; suite green. **Step 5:** README "zeta secureboot" row; commit "zeta secureboot: own keys, Microsoft, Zeta and CachyOS EAC in the firmware db".

### Task 6: Remove MOK; kernel-zeta default follows the db

**Files:**
- Modify: `installer/zeta_installer/kernel_repo.py`, `install.py`, `tools.py`, `app.py`, `config.py`, README
- Test: `installer/tests/test_plan.py`, `test_tools.py`, `test_tui.py`

**Interfaces:**
- Consumes: `secureboot.firmware`, `secureboot.zeta_in_db`, `secureboot.enrol_plan`.
- Produces: `kernel_repo` without `AKMODS_CERT`, `DKMS_CERT`, `mok_password`; `install.mok_request` deleted; installer cfg keys `secure_boot` and `setup_mode` (from `secureboot.firmware(EFIVARS)` at start); `install.plan` adds, with GRUB and `setup_mode`, a step "Secure Boot keys" = `secureboot.enrol_plan(date, r)` before "Finishing"; `app.secure_boot_notice(cfg) -> str` replaces `mok_notice`; `tools._zeta_kernel` and `tools.activate` use `secureboot.zeta_in_db(sh)` instead of `mokutil --test-key`.
- [ ] **Step 1: failing tests** — `test_no_mok_left` (`grep -r "mokutil --import\|mok_password\|kmodgenca\|generate_mok" installer/zeta_installer` is empty — written as a Python file scan); `test_plan_enrols_keys_in_setup_mode` (cfg `setup_mode=True`, grub → step "Secure Boot keys" exists and its last efi-updatevar writes PK; with `setup_mode=False` or systemd-boot → no such step); `test_packages_no_akmods` (`zeta` kernel → packages include `kernel`, not `akmods`/`dkms`; include `efitools`, `sbsigntools`, `mokutil`); `test_secure_boot_notice` (setup_mode → "turn Secure Boot on in the BIOS at the next boot"; SB on without Setup Mode → "run zeta secureboot setup"); `test_zeta_kernel_waits_for_db` (tools: SB on, Zeta cert not in db → installs, enables the service, prints the `zeta secureboot setup` advice, no mokutil import); `test_activate_switches_once_zeta_in_db`.
- [ ] **Step 2:** FAIL (and the old MOK tests now fail too: rewrite them to the new rule rather than delete coverage). **Step 3:** implement. **Step 4:** full suite green; regenerate TUI screenshots with `tools/screenshots.py` if the kernel help text changed, view the menu screenshot. **Step 5:** commit "Secure Boot without MOK: Zeta's key lives in the firmware db".

### Task 7: fortnite.py, `zeta fortnite` and the installer choice

**Files:**
- Create: `installer/zeta_installer/fortnite.py`, `installer/zeta_installer/nvidia-noopen-pciids.txt` (copied from RPM Fusion's `nvidia-kmod-noopen-pciids.txt`, with its source noted at the top)
- Modify: `config.py` (KERNELS `zeta-eac`), `install.py`, `app.py`, `tools.py` (register `fortnite`), `rebrand.py` (state `fortnite`), README, `site/installer.html`
- Test: `installer/tests/test_fortnite.py`, `test_plan.py`, `test_tui.py`

**Interfaces:**
- Consumes: `secureboot.firmware`, `secureboot.enrolled`, `secureboot.eac_ca_in_db`; Task 3 package names and `/usr/lib/zeta/eac/zeta-eac-sync`, `/usr/lib/zeta/eac/systemd-bootx64.efi`.
- Produces:
  - `EAC_OPTIONS` (Global Constraints string); `ESP = "/boot/efi"`; `ENTRY = "loader/entries/zeta-fortnite.conf"`; `LABEL = "Zeta Fortnite"`.
  - `eac_cmdline(proc_cmdline: str) -> str`: drops `BOOT_IMAGE=`, `initrd=` and any existing `lockdown=`, `lsm=`, `iommu.passthrough=`, `intel_iommu=`, `module.sig_enforce=`, `sysctl.kernel.kexec_load_disabled=`, then appends `EAC_OPTIONS`.
  - `gpu(lspci_nn: str, noopen: set[str]) -> str | None`: `None` (no `[10de:` VGA/3D controller), `"nvidia-580xx"` (device id in noopen), else `"nvidia-open"`; looks only at NVIDIA lines, so hybrid laptops follow the NVIDIA GPU.
  - `eac_packages(gpu: str | None, zfs: bool, r8125: bool) -> list[str]`: `kernel-cachyos-eac`, `systemd-boot-cachyos-signed`, `cachyos-eac-ca`, plus `kernel-cachyos-eac-<gpu>`, `-zfs`, `-r8125` when wanted; `zeta_packages(gpu, zfs) -> list[str]` the kernel-zeta counterparts (`kernel-zeta-nvidia-open|580xx`, `kernel-zeta-zfs`) plus the userspace (`xorg-x11-drv-nvidia` or `xorg-x11-drv-nvidia-580xx`, `zfs`).
  - `setup_plan(cmdline: str, machine_id: str, kver: str, r: str = "") -> list`: copy systemd-boot to `{r}{ESP}/EFI/cachyos-eac/systemd-bootx64.efi`; `Write` `{r}{ESP}/loader/loader.conf` (`default zeta-fortnite.conf`, `timeout 0`); `Write` the entry (`title Zeta Fortnite`, `linux /<machine-id>/linux-cachyos-eac/vmlinuz`, `initrd …/initramfs.img`, `options <cmdline>`); run `zeta-eac-sync kver`; `efibootmgr --create … --label "Zeta Fortnite" --loader '\EFI\cachyos-eac\systemd-bootx64.efi'` only if no entry with that label exists; then `efibootmgr -o` restores the previous BootOrder (the new entry must not become the default).
  - `checks(efivars: Path, sh, root: Path) -> list[tuple[str, bool, str]]`: Secure Boot on; CachyOS EAC CA in db; no MOK; TPM 2.0 (`/sys/class/tpm/tpm0/tpm_version_major` == 2); IOMMU (`/sys/class/iommu` non-empty); GRUB; `kernel-cachyos-eac` installed; ESP copy present and same size as `/usr/lib/modules/<kver>/vmlinuz`. Each third field is the plain-English fix.
  - `fortnite_main(args, root=Path("/"), sh=None) -> int`: `setup` (refuses without GRUB, x86-64-v3, ESP mounted at `/boot/efi` with ≥100 MiB free; installs `eac_packages` + `zeta_packages` with dnf from the Zeta repo, then `setup_plan`); `status` (prints checks, exit 0 only if all ok); no argument = `status` checks, then confirm, then `efibootmgr -n <num of "Zeta Fortnite">` and `systemctl reboot`.
  - `config.KERNELS["zeta-eac"] = ("Zeta + Fortnite (CachyOS EAC)", ["kernel-zeta", "kernel-zeta-devel"], "zeta")`, right after `zeta`; `install.validate` applies every `zeta` rule to `zeta-eac` too; `install.plan` for `zeta-eac` = the `zeta` plan + `eac_packages`/`zeta_packages` in the package step + `setup_plan(…, r)` in Finishing; `rebrand.state_json` records `kernel: "zeta"` and `fortnite: true` for `zeta-eac` (and `fortnite: false` otherwise); `app` default kernel stays `zeta`.
- [ ] **Step 1: failing tests** (`tests/test_fortnite.py` + plan/TUI):
  - `test_eac_cmdline` (`BOOT_IMAGE=(hd0)/vmlinuz root=UUID=x ro rootflags=subvol=root lsm=foo quiet initrd=/x` → `root=UUID=x ro rootflags=subvol=root quiet ` + EAC_OPTIONS, exactly one `lsm=`).
  - `test_gpu_choice` (no NVIDIA → None; `[10de:1c82]` with 1c82 in noopen → `nvidia-580xx`; `[10de:2684]` → `nvidia-open`; Intel `[8086:a7a0]` + `[10de:28e0]` → `nvidia-open`).
  - `test_setup_plan_keeps_boot_order` (efibootmgr create then `-o` with the order read before; loader.conf has `timeout 0`).
  - `test_setup_refuses_small_or_missing_esp` (no `/boot/efi` mount in `findmnt` output → exit 1 "EFI partition"; 50 MiB free → exit 1 "100 MiB").
  - `test_status_lists_each_failure_with_its_fix` (TPM missing, IOMMU empty, MOK present → three failing lines, exit 1).
  - `test_fortnite_boots_once` (all checks ok, `-y` → `efibootmgr -n 0004` then `systemctl reboot`).
  - `test_installer_offers_zeta_eac` (TUI kernel choices include `Zeta + Fortnite (CachyOS EAC)` right after Zeta; default still `zeta`); `test_plan_zeta_eac` (packages include `kernel-cachyos-eac` and `systemd-boot-cachyos-signed`, Finishing writes `loader/entries/zeta-fortnite.conf`; validate rejects it with systemd-boot or a non-v3 CPU); `test_state_records_fortnite`.
- [ ] **Step 2:** FAIL. **Step 3:** implement; the GPU and ZFS choice in the installer: GPU from the live system's `lspci -nn`; ZFS only if the user's package list asks for it (today: never at install → `zfs=False`). **Step 4:** suite green; screenshots regenerated and the kernel menu viewed (black and white). **Step 5:** README rows `zeta fortnite`, site text; commit "zeta fortnite and the installer's Zeta + Fortnite choice".

### Task 8: Keep NVIDIA and ZFS userspace in step (versionlock)

**Files:**
- Modify: `installer/zeta_installer/tools.py` (`update_main`), `install.py` (lock at install), `config.py` (lists)
- Create: `installer/zeta_installer/versionlock.py`
- Test: `installer/tests/test_versionlock.py`

**Interfaces:**
- Consumes: `versions.json` from Tasks 2/4 at `https://knsumed.github.io/zeta/repo/kernel/fedora-$REL-x86_64/versions.json`.
- Produces: `LOCKED = {"nvidia": [...], "nvidia-580xx": [...], "zfs": [...]}` (NVIDIA: `xorg-x11-drv-nvidia`, `-libs`, `-cuda`, `-cuda-libs`, `-power`, `nvidia-settings`, `nvidia-modprobe`, `nvidia-persistenced`; the 580xx set is the same names with `-580xx` after `xorg-x11-drv-nvidia` and for `nvidia-settings`/`nvidia-modprobe`/`nvidia-persistenced` as RPM Fusion names them; ZFS: `zfs`, `libzfs*`, `libzpool*`, `libnvpair*`, `libuutil*`); `lock_target(versions: dict | None, fortnite: bool) -> dict | None` (None if missing; with fortnite, None unless `zeta` and `eac` agree on all three); `lock_commands(target: dict) -> list[str]` (`dnf versionlock delete …` then `dnf versionlock add …` per family; exact spec form confirmed in a fedora:45 container with `python3-dnf-plugin-versionlock`/dnf5 equivalent); `update_main` runs them before `dnf upgrade` when the target changed, and prints which versions are held and why.
- [ ] **Step 1: failing tests** — `test_lock_target` (matching sets → dict; fortnite and EAC behind → None); `test_lock_unchanged_when_sets_differ_or_missing` (update_main with no versions.json → no versionlock command, `dnf upgrade` still runs, exit 0); `test_lock_commands_cover_all_families`; `test_install_locks_when_nvidia_or_zfs_installed` (plan contains versionlock commands when `zeta_packages` added NVIDIA).
- [ ] **Step 2:** FAIL. **Step 3:** implement (fetch with `curl -fsS`, failure = None). **Step 4:** suite green; in fedora:45, `dnf versionlock add xorg-x11-drv-nvidia-620.85.02-*` form verified. **Step 5:** commit "zeta update keeps NVIDIA and ZFS userspace matched with the published kernels".

### Task 9: End-to-end Secure Boot and Fortnite boot in OVMF (by hand, before the first release)

**Files:**
- Create: `tools/ovmf-test.md` (the procedure and the expected output; no code)

- [ ] **Step 1:** in a fedora:45 container with `edk2-ovmf`, `swtpm`, `qemu-system-x86`: a Zeta install (GRUB, `zeta-eac`) in a VM with OVMF in Setup Mode (empty vars) and a swtpm TPM 2.0, Q35 with `intel-iommu`. Expected: install log shows the four efi-updatevar writes; after enabling Secure Boot (OVMF vars), kernel-zeta boots (`mokutil --sb-state` → enabled, `cat /sys/kernel/security/lockdown` → `[integrity]`), `modinfo`-loaded `zfs`; `zeta fortnite status` all ok; `zeta fortnite` boots `linux-cachyos-eac` (`uname -r` contains `eac`; `/proc/cmdline` ends with the EAC options; `systemd-analyze pcrs 9` non-zero); next reboot is kernel-zeta again.
- [ ] **Step 2:** write what happened in `tools/ovmf-test.md`; any failure becomes a fix with a test in the owning task's files. Commit "Secure Boot and Fortnite checked end to end in OVMF".
- Needs the owner only for the real keys (Task 8 of the kernel-zeta plan); the test uses throw-away Zeta keys.
