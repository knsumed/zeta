# NVIDIA and ZFS for kernel-zeta, out of the box Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Owner's change of 13 December 2026:** "oublie le kernel eac", "fais juste que tout marche", "ça doit marcher comme Fedora, out of the box". The CachyOS EAC kernel, `zeta fortnite`, the firmware-db Secure Boot setup (`zeta secureboot`) and the removal of MOK are dropped. Secure Boot keeps the existing MOK flow (one confirmation at the first boot, as Fedora does for akmods). Old tasks 3, 4 (EAC packaging) and 5, 6, 7 (db keys, MOK removal, Fortnite) are gone; old 8 and 9 are now 4 and 5, and a new Task 3 installs the NVIDIA driver automatically.

**Goal:** kernel-zeta ships NVIDIA (open + 580xx) and ZFS modules prebuilt and signed with the kernel, the installer and `zeta kernel zeta` install the right NVIDIA driver automatically when the machine has an NVIDIA GPU, and updates never leave the driver and the module out of step.

**Architecture:** Kernel side: kernel-zeta's spec builds signed NVIDIA/ZFS subpackages at the userspace versions of RPM Fusion/OpenZFS, with a version gate before publication. Machine side: a small `gpu.py` picks the packages from `lspci -nn`; `versionlock.py` holds the NVIDIA/ZFS userspace at the versions published for kernel-zeta.

**Tech Stack:** Python 3 (installer, Textual TUI, pytest), bash, rpm spec, GitHub Actions, dnf versionlock, QEMU/OVMF for the end-to-end check.

**Spec:** `docs/superpowers/specs/2026-12-13-secure-boot-fortnite-design.md` — only its NVIDIA/ZFS subpackage, version-gate and versionlock parts still apply (see its header note); `docs/superpowers/specs/2026-12-12-kernel-zeta-design.md` stays the authority for Secure Boot (MOK) and the default kernel.

## Global Constraints

- Everything user-facing and in the repo is English; the owner speaks French (chat only).
- Out of the box: no step the user must do by hand beyond what Fedora asks (at most the one MOK confirmation at the first boot under Secure Boot, already in place).
- Secure Boot: the existing MOK flow stays as it is (Zeta key + akmods + DKMS keys in one request); nothing writes PK/KEK/db.
- The NVIDIA and ZFS modules of kernel-zeta are signed by the kernel's build key (built in, trusted without MOK once kernel-zeta runs).
- Versions on 13 December 2026: NVIDIA 620.85.02, 580xx 580.196.07, ZFS 2.4.5.
- Tests: `cd installer && python3 -m pytest -q`; tests needing rpm/rpmbuild/createrepo skip on the host and run in `registry.fedoraproject.org/fedora:45` (as in `tests/test_kernel_scripts.py`).
- Commits: identity `tfemdev`, message ends with the session's Co-Authored-By / Claude-Session lines; branch `kernel-zeta`; push after each task.

## Review Focus

1. Hybrid laptop (Intel or AMD iGPU + NVIDIA dGPU) → the NVIDIA side decides; an AMD-only or Intel-only machine gets no NVIDIA package. (Task 3 test `test_gpu_choice`.)
2. NVIDIA GPU too old for the open modules (in RPM Fusion's no-open list) → 580xx driver and `kernel-zeta-nvidia-580xx`, never both families. (Task 3 test `test_gpu_choice`.)
3. NVIDIA GPU but the user chose no RPM Fusion → installs nothing NVIDIA, says so on the last screen, install still succeeds. (Task 3 test `test_no_rpmfusion_no_nvidia`.)
4. Non-Zeta kernel chosen (Fedora, LTS, CachyOS, Xanmod) with an NVIDIA GPU → `akmod-nvidia` (or `akmod-nvidia-580xx`), not the kernel-zeta module. (Task 3 test `test_packages_per_kernel`.)
5. `versions.json` missing (first run, offline) → `zeta update` leaves the lock as it is and still updates the rest. (Task 4 test `test_lock_unchanged_when_missing`.)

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
- Produces: RPMs `kernel-zeta-nvidia-open`, `kernel-zeta-nvidia-580xx`, `kernel-zeta-zfs` (each `Requires: kernel-zeta-core = %{version}-%{release}`); `version-gate.sh RPMDIR "k=v,…"` exits 0 only if every module RPM's version (RPM tag `%{VERSION}` of the module package's `Provides: nvidia-kmod`/`zfs-kmod`) equals the userspace value; `publish.sh` also writes `versions.json` next to `repodata/`: `{"zeta": {"kernel": VR, "nvidia": X, "nvidia-580xx": Y, "zfs": Z}}`.

- [ ] **Step 1: failing tests**
  - `test_spec_builds_signed_nvidia_and_zfs_subpackages`: spec has `%package nvidia-open`, `%package nvidia-580xx`, `%package zfs`; `Provides: nvidia-kmod = 3:%{_nv_ver}` on nvidia-open, `Provides: nvidia-kmod = 3:%{_nv580_ver}` on 580xx (RPM Fusion's epoch is 3), `Provides: zfs-kmod = %{_zfs_ver}`; `Conflicts: akmod-nvidia`, `Conflicts: zfs-dkms`; `Source10` is NVIDIA's `open-gpu-kernel-modules/archive/%{_nv_ver}`, `Source11` contains `xorg-x11-drv-nvidia-580xx-kmodsrc`, `Source12` is OpenZFS's `zfs-%{_zfs_ver}.tar.gz` release; modules are installed before the `modules_install` signing step so `MODULE_SIG_ALL` signs them (assert the install lines come before the sign/strip section, the way the existing nvidia block does); `_build_nv` no longer exists.
  - `test_zeta_config_no_longer_mentions_mokmanager`: `MokManager` not in `kernel/zeta.config`.
  - `test_boot_test_loads_zfs_and_nvidia`: `boot-test.sh` modprobes `zfs` and tries `nvidia` (prints `nvidia=ok|nogpu|fail`; `nogpu` = module refused with `No such device`, accepted) and still requires `ZETA-BOOT-OK`.
  - `test_version_gate` (fedora container): fake RPMs built with rpmbuild providing `nvidia-kmod = 3:620.85.02` and `zfs-kmod = 2.4.5` → exit 0 with matching string, exit 1 naming the mismatch otherwise.
  - `test_publish_writes_versions_json` (fedora container).
  - `test_kernel_workflow_gates_versions`: `kernel.yml` has no `modules-gate`, runs `userspace-versions.sh`, passes `--modules` to bump.py, and the publish job needs a `version-gate` step.
- [ ] **Step 2:** run them → FAIL.
- [ ] **Step 3:** implement. The spec already has a CachyOS `nvidia-open` block behind `%if %{_build_nv}` (Source10, Patch10, build at ~line 223, install at ~line 362, `%package nvidia-open` at ~line 522), switched off: remove the `_build_nv` switch so it is always built, fix its Provides/Conflicts as tested, and add the 580xx and zfs blocks beside it in the same shape. NVIDIA open: build from `kernel-open/` with the kernel's LLVM toolchain (`make … LLVM=1`, as kernel-zeta itself). 580xx: build `kernel/` of the kmodsrc tarball the same way (the `LD=ld.lld` fragment from the devel Makefile already handles NVIDIA's `LD=ld`; reuse it by building against the in-tree build dir). ZFS: `./configure --with-linux=… --with-linux-obj=…`, `make -C module`. Licence files of each go to `%license`. Reword the keyring comment in `zeta.config`. Drop `modules-gate.sh`.
- [ ] **Step 4:** tests PASS (host + fedora container); actionlint clean on `kernel.yml`.
- [ ] **Step 5:** full local build in fedora:45 (as before: `scratchpad/build-local.sh` with a test key) → the three subpackages exist; `version-gate.sh` passes against `userspace-versions.sh 45`; `boot-test.sh` → `ZETA-BOOT-OK … zfs=ok nvidia=nogpu`; `modinfo -F signer` of `nvidia.ko`, `zfs.ko` = the kernel's build key.
- [ ] **Step 6:** commit "kernel-zeta: NVIDIA open, 580xx and ZFS built and signed with the kernel".

### Task 3: The right NVIDIA driver, automatically

**Files:**
- Create: `installer/zeta_installer/gpu.py`, `installer/zeta_installer/nvidia-noopen-pciids.txt` (copied from RPM Fusion's `nvidia-kmod-noopen-pciids.txt` in the `xorg-x11-drv-nvidia` package sources, with its source and date noted in a `#` header line)
- Modify: `installer/zeta_installer/install.py` (`packages`), `tools.py` (`zeta kernel`), `app.py` (last-screen note), README
- Test: `installer/tests/test_gpu.py`, `test_plan.py`, `test_tools.py`

**Interfaces:**
- Consumes: Task 2 package names `kernel-zeta-nvidia-open`, `kernel-zeta-nvidia-580xx`.
- Produces:
  - `NOOPEN: set[str]` (lowercase 4-hex device ids read from the txt file, `#` lines ignored).
  - `nvidia(lspci_nn: str, noopen: set[str] = NOOPEN) -> str | None`: `None` when no `[10de:xxxx]` line of class VGA/3D/Display; `"580xx"` when any such NVIDIA device id is in `noopen`; else `"open"`. Non-NVIDIA lines are ignored, so hybrids follow the NVIDIA GPU.
  - `nvidia_packages(family: str | None, kernel: str) -> list[str]`: `[]` for None; for `kernel == "zeta"`: `open` → `["xorg-x11-drv-nvidia", "xorg-x11-drv-nvidia-cuda", "kernel-zeta-nvidia-open"]`, `580xx` → `["xorg-x11-drv-nvidia-580xx", "xorg-x11-drv-nvidia-580xx-cuda", "kernel-zeta-nvidia-580xx"]`; other kernels: the same driver pair plus `akmod-nvidia` / `akmod-nvidia-580xx`.
  - Installer: cfg key `nvidia` (set at start from the live system's `lspci -nn`); `install.packages(cfg)` adds `nvidia_packages(cfg["nvidia"], cfg["kernel"])` only when `cfg["repos"]` is `both` or `rpmfusion` (RPM Fusion nonfree is already set up then); `app` last screen says "NVIDIA driver not installed: RPM Fusion was not selected" when an NVIDIA GPU was found without it.
  - `zeta kernel zeta` (and switching to any kernel) installs `nvidia_packages(nvidia(lspci), target)` for the target kernel when an NVIDIA GPU is present, and removes the other kernel family's module package (`kernel-zeta-nvidia-*` vs `akmod-nvidia*`) only after the install succeeded.
- [ ] **Step 1: failing tests**
  - `test_gpu_choice`: no NVIDIA (`00:02.0 VGA compatible controller [0300]: Intel … [8086:a7a0]`) → None; `[10de:1c82]` with `{"1c82"}` → `"580xx"`; `[10de:2684]` → `"open"`; Intel `[8086:a7a0]` + `3D controller [0302]: NVIDIA … [10de:28e0]` → `"open"`; AMD `[1002:73df]` only → None.
  - `test_noopen_list_loads` (file parses; ≥100 ids; all 4-hex lowercase; `1c82` (GTX 1050 Ti, Pascal) present).
  - `test_packages_per_kernel` (zeta/open, zeta/580xx, fedora/open → `akmod-nvidia`, lts/580xx → `akmod-nvidia-580xx`).
  - `test_no_rpmfusion_no_nvidia` (repos `flatpak` + nvidia `open` → no NVIDIA package, last-screen note present; repos `both` → packages present).
  - `test_zeta_kernel_installs_nvidia_module` (tools FakeShell: lspci shows `[10de:2684]` → dnf install includes `kernel-zeta-nvidia-open`; failure of the install → no removal command).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** implement. Get the no-open list from RPM Fusion's `xorg-x11-drv-nvidia` source (pkgs git or SRPM, untrusted download: read as data only).
- [ ] **Step 4:** full suite green; regenerate TUI screenshots with `tools/screenshots.py` if a visible text changed.
- [ ] **Step 5:** commit "Install the NVIDIA driver that matches the GPU and the kernel".

### Task 4: Keep NVIDIA and ZFS userspace in step (versionlock)

**Files:**
- Create: `installer/zeta_installer/versionlock.py`
- Modify: `installer/zeta_installer/tools.py` (`update_main`), `install.py` (lock at install)
- Test: `installer/tests/test_versionlock.py`

**Interfaces:**
- Consumes: `versions.json` from Task 2 (`{"zeta": {"kernel": VR, "nvidia": X, "nvidia-580xx": Y, "zfs": Z}}`) at `https://knsumed.github.io/zeta/repo/kernel/fedora-$REL-x86_64/versions.json`; Task 3 package names.
- Produces: `LOCKED = {"nvidia": [...], "nvidia-580xx": [...], "zfs": [...]}` (NVIDIA: `xorg-x11-drv-nvidia`, `-libs`, `-cuda`, `-cuda-libs`, `-power`, `nvidia-settings`, `nvidia-modprobe`, `nvidia-persistenced`; 580xx: RPM Fusion's names of the same set for the 580xx branch — check them with `dnf repoquery` in fedora:45; ZFS: `zfs`, `libzfs*`, `libzpool*`, `libnvpair*`, `libuutil*`); `lock_target(versions: dict | None) -> dict | None` (the `zeta` entry, or None when missing or malformed); `lock_commands(target: dict, installed: set[str]) -> list[str]` (`dnf versionlock delete …` then `dnf versionlock add <name>-<version>-*` only for the families with a package installed); `update_main` runs them before `dnf upgrade` only when the running everyday kernel is kernel-zeta, and prints which versions are held and why.
- [ ] **Step 1: failing tests** — `test_lock_target` (valid → dict; missing/garbled → None); `test_lock_unchanged_when_missing` (update_main with no versions.json → no versionlock command, `dnf upgrade` still runs, exit 0); `test_lock_commands_cover_installed_families_only`; `test_no_lock_on_other_kernels`; `test_install_locks_when_nvidia_installed` (zeta kernel + NVIDIA → plan has versionlock commands after the package step).
- [ ] **Step 2:** FAIL. **Step 3:** implement (fetch with `curl -fsS`, failure = None; install `python3-dnf-plugin-versionlock` or the dnf5 equivalent — confirm which in fedora:45). **Step 4:** suite green; in fedora:45, the exact `dnf versionlock add` form verified. **Step 5:** commit "zeta update keeps NVIDIA and ZFS userspace matched with kernel-zeta".

### Task 5: End-to-end check in a VM, with and without Secure Boot

**Files:**
- Create: `tools/vm-test.md` (procedure and observed output; no code), any small helper under `tools/` it needs
- Modify: README / `site/` where NVIDIA, ZFS or Secure Boot are described

- [ ] **Step 1:** fedora:45 container with `edk2-ovmf`, `qemu-system-x86`; a Zeta install (GRUB, kernel `zeta`) from the current branch's installer into a VM disk, using the Task 2 RPMs from the local build served as a local repo (throw-away Zeta test key, not the owner's).
  - Secure Boot off (`OVMF_VARS.fd`): kernel-zeta boots by default; `modprobe zfs` works; `modinfo -F signer nvidia` names the kernel's build key.
  - Secure Boot on with the Microsoft keys (`OVMF_VARS.secboot.fd`, like a shop-bought PC): the first boot shows MokManager (confirm it with QEMU `sendkey`, password from the install log of the test run); after it, kernel-zeta boots, `mokutil --sb-state` → enabled, `modprobe zfs` works.
- [ ] **Step 2:** write what happened in `tools/vm-test.md`; any failure becomes a fix with a test in the owning task's files; README/site wording updated (no Fortnite/EAC claims). Commit "kernel-zeta, NVIDIA and ZFS checked end to end in a VM".
