# kernel-zeta Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A signed CachyOS-based `kernel-zeta`, built, boot-tested and published by GitHub Actions, installable with dnf, and the installer's default kernel.

**Architecture:** `kernel/` holds the RPM spec (fork of CachyOS's `kernel-cachyos-lto.spec`), Zeta's config changes, the boot logo, and small scripts (bump, boot test, publish) that the workflow calls, so each can be run and tested outside CI. The installer and `zeta kernel` gain a `zeta` kernel whose source is the Zeta dnf repository instead of a COPR.

**Tech Stack:** RPM spec, bash, Python 3 (pytest), GitHub Actions, `sbsign`/`sbverify`, `rpmsign`, `createrepo_c`, QEMU.

**Spec:** `docs/superpowers/specs/2026-12-12-kernel-zeta-design.md`

## Global Constraints

- Package `kernel-zeta`; `Release: <CachyOS -N>.<Zeta build>.zeta%{?dist}`, e.g. `7.3.8-1.2.zeta.fc45`; provides `installonlypkg(kernel)`.
- Config: `SCHED_BORE`, `SCHED_CLASS_EXT`, `HZ_1000`, `X86_64_VERSION=3`, `LTO_CLANG_THIN`, `PREEMPT_DYNAMIC` + `PREEMPT`, `TCP_CONG_BBR=y` + `DEFAULT_BBR`, `LRU_GEN` + `LRU_GEN_ENABLED`, `MODULE_SIG`, `LOGO` with the scythe. Mitigations at kernel default.
- Repo baseurl `https://knsumed.github.io/zeta/repo/kernel/fedora-$releasever-x86_64/`, `gpgcheck=1`, `gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-zeta`.
- Public keys: `kernel/keys/zeta-secureboot.der`, `kernel/keys/RPM-GPG-KEY-zeta`. Private keys only in Actions secrets `ZETA_SB_KEY`, `ZETA_SB_CERT`, `ZETA_GPG_KEY`; never in the repo, logs or RPMs.
- Supported Fedora releases listed in `kernel/releases` (today `45`).
- Publish only if build, `sbverify`, `rpm -K`, ZFS + NVIDIA module builds and the QEMU boot all pass. Keep the last 3 Releases.
- Fedora kernel always installed too; the installer leaves it the default until `zeta-kernel-default.service` sees the Zeta key enrolled (or Secure Boot off).
- MOK password: digits only.
- All UI text, code and docs in English; strictly black and white.

## Review Focus

- A CPU without x86-64-v3 must never get kernel-zeta as default (installer falls back to `fedora`; `zeta kernel zeta` refuses) — tests in Task 6 and Task 7.
- A rebuild of the same CachyOS tag (config change) must produce a higher NEVR or dnf ignores it — test in Task 2.
- Secrets must not reach logs: the workflow writes them to files with `umask 077` and never `echo`s them; `set -x` is never on in steps that touch them — checked by the grep test in Task 5.
- Secure Boot on but MOK confirmation missed: the system still boots the Fedora kernel — test in Task 6.
- Publishing must not touch the site files on `gh-pages` outside `repo/` — test in Task 5.

---

### Task 1: Key generation script

**Files:**
- Create: `kernel/keys/make-keys.sh`, `kernel/keys/README.md`
- Test: `installer/tests/test_kernel_scripts.py`

**Interfaces:**
- Produces: `make-keys.sh [--no-upload] OUTDIR` → `OUTDIR/zeta-secureboot.{key,crt,der}`, `OUTDIR/zeta-rpm.asc` (private), `OUTDIR/RPM-GPG-KEY-zeta` (public); with upload, runs `gh secret set ZETA_SB_KEY/ZETA_SB_CERT/ZETA_GPG_KEY -R knsumed/zeta` from those files and copies the two public files into `kernel/keys/`.

- [ ] **Step 1: test** `test_make_keys_creates_a_secure_boot_cert_and_gpg_key`: run with `--no-upload` into tmp; assert `openssl x509 -in .crt -noout -subject` contains `CN = Zeta Secure Boot`; `.der` parses; `gpg --show-keys RPM-GPG-KEY-zeta` lists one key with uid `Zeta kernel`; private files mode `600`; nothing written under `kernel/keys/`.
- [ ] **Step 2:** run, expect FAIL (no script).
- [ ] **Step 3:** implement: `openssl req -new -x509 -newkey rsa:2048 -nodes -days 7300 -subj "/CN=Zeta Secure Boot/"` with `extendedKeyUsage=codeSigning`; GPG RSA 4096, no passphrase, in a temporary `GNUPGHOME`; refuses to overwrite existing keys.
- [ ] **Step 4:** run, expect PASS. **Step 5:** commit.

### Task 2: Spec, config and logo

**Files:**
- Create: `kernel/kernel-zeta.spec` (fork of upstream `kernel-cachyos-lto.spec`, credited in a header comment), `kernel/zeta.config`, `kernel/logo/logo_zeta_clut224.ppm`, `tools/make_boot_logo.py`, `kernel/check-config.sh`, `kernel/releases`
- Test: `installer/tests/test_kernel_scripts.py`

**Interfaces:**
- Produces: spec macros `_basekver`, `_stablekver`, `_cachyos_release`, `_zeta_build`; `%install` signs `vmlinuz` with `sbsign` when macro `_sb_key`/`_sb_cert` are defined (`rpmbuild --define "_sb_key /path"`), and skips signing otherwise. Subpackages as upstream (`-core`, `-modules`, `-modules-core`, `-devel`, `-devel-matched`), nvidia subpackage removed.
- `zeta.config`: lines `scripts/config` arguments (one option per line, e.g. `-e SCHED_CLASS_EXT`), applied after upstream's own lines in `%prep`.
- `check-config.sh CONFIG` exits non-zero naming every Global Constraints option missing from a built `.config`.

- [ ] **Step 1: tests** `test_spec_release_carries_the_zeta_build` (`rpmspec -q --qf '%{VERSION}-%{RELEASE}\n' --define 'dist .fc45'` gives `X.Y.Z-N.B.zeta.fc45` for the spec's macros), `test_rebuild_of_the_same_tag_sorts_newer` (bumping `_zeta_build` gives a NEVR greater per `rpmdev-vercmp`), `test_boot_logo_is_a_224_colour_ppm_in_black_and_white` (P3/P6 header, ≤224 colours, all pixels grey with R=G=B).
- [ ] **Step 2:** run, expect FAIL.
- [ ] **Step 3:** write the spec, `zeta.config`, logo tool (from `installer/zeta_installer/assets/logo-dark.png`, 80×80), `check-config.sh`, `kernel/releases` = `45`. In `%prep`, copy the PPM over `drivers/video/logo/logo_linux_clut224.ppm`.
- [ ] **Step 4:** run tests, PASS. Then `rpmbuild -bp` in the zeta-builder container (sources fetched by `spectool -g`), `make olddefconfig`, `check-config.sh .config` → no output, exit 0. Record whether BBRv3 and le9 were already present; add the CachyOS/kernel-patches patch only if not.
- [ ] **Step 5:** commit.

### Task 3: Version bump

**Files:** Create `kernel/bump.py`. Test: `installer/tests/test_kernel_bump.py`

**Interfaces:**
- Produces: `newest_tag(tags: list[str], branch: str) -> str | None` (tags `cachyos-X.Y.Z-N`, same `X.Y` as `branch`, or the highest `X.Y` when `branch == "latest"`); `bump(spec_text: str, tag: str | None, kernel_changed: bool) -> str` (new tag: set the three macros, `_zeta_build 1`; same tag and `kernel_changed`: `_zeta_build + 1`; otherwise unchanged); CLI `bump.py SPEC [--tags-from-git URL] [--kernel-changed]` prints `changed` or `unchanged`.

- [ ] **Step 1: tests** for: newest of `cachyos-7.3.8-1`, `cachyos-7.3.10-1`, `cachyos-7.3.9-2`, `cachyos-7.4.0-rc3-1` is `cachyos-7.3.10-1` (rc ignored); a higher `-N` on the same version wins; new tag resets build to 1; same tag + change → build+1; same tag, no change → text identical.
- [ ] **Step 2–4:** fail, implement, pass. **Step 5:** commit.

### Task 4: QEMU boot test

**Files:** Create `kernel/boot-test.sh`.

**Interfaces:**
- Produces: `boot-test.sh RPMDIR RELEASEVER` → builds a 4 GB raw image with `dnf --installroot` (`@core`, the RPMs, `systemd-boot`-free: boot with QEMU `-kernel/-initrd` directly), adds a unit printing `ZETA-BOOT-OK $(uname -r)` and the result of `modprobe btrfs` to the serial console after `multi-user.target`, boots with `-enable-kvm -cpu host` when `/dev/kvm` exists, else TCG `-cpu max`; exit 0 only if the marker with the expected `uname -r` appears within `TIMEOUT` (default 600 s).

- [ ] **Step 1:** run it here against the Fedora 45 `kernel` RPMs (TCG, `TIMEOUT=1800`): expect exit 0 and the marker in the log. Run it with a deliberately broken initrd (`BREAK=1` env, which truncates it): expect exit 1.
- [ ] **Step 2:** commit.

### Task 5: Workflow and publishing

**Files:** Create `.github/workflows/kernel.yml`, `kernel/publish.sh`, `kernel/modules-gate.sh`. Test: `installer/tests/test_kernel_scripts.py`

**Interfaces:**
- Consumes: Tasks 1–4.
- `modules-gate.sh RPMDIR RELEASEVER`: in a fresh `fedora:RELEASEVER` container installs the kernel `-core`/`-devel`, `zfs-dkms` (OpenZFS repo) and `akmod-nvidia` (RPM Fusion nonfree), runs `dkms autoinstall -k KVER` and `akmods --kernels KVER`; exit 0 only if both `.ko` files exist.
- `publish.sh RPMDIR RELEASEVER TAG PAGESDIR`: `createrepo_c --baseurl https://github.com/knsumed/zeta/releases/download/TAG/ PAGESDIR/repo/kernel/fedora-RELEASEVER-x86_64/` (repodata only, RPMs not copied); touches nothing else in PAGESDIR.
- Workflow jobs: `watch` (cron `17 */6 * * *`, `workflow_dispatch`, push on `kernel/**`) → `build` (matrix from `kernel/releases`, container `fedora:${{ matrix.rel }}`, free disk, secrets to files under `umask 077`, `rpmbuild -bb --define _sb_key ... --define _sb_cert ...`, `rpmsign --addsign`) → `verify` (`sbverify`, `rpm -K`) → `modules` → `boot` → `publish` (GitHub Release `kernel-VER-REL`, `publish.sh` into a `gh-pages` checkout, commit, push; delete Releases beyond the 3 newest).

- [ ] **Step 1: tests** `test_publish_only_writes_repo_metadata` (run `publish.sh` on a tmp PAGESDIR containing `index.html` and two dummy signed-or-not RPMs: `index.html` unchanged, `repodata/repomd.xml` exists, `primary.xml.gz` has `xml:base` with the Release URL, no `.rpm` copied); `test_workflow_never_prints_secrets` (parse `kernel.yml`: every step whose `run` mentions `secrets.` has no `set -x`, no `echo ${{ secrets`, and writes them with `umask 077`); `test_workflow_publish_needs_every_gate` (`publish.needs` ⊇ `{build, verify, modules, boot}`).
- [ ] **Step 2–4:** fail, implement, pass. `actionlint` clean if available.
- [ ] **Step 5:** commit.

### Task 6: Installer

**Files:** Modify `installer/zeta_installer/config.py`, `install.py`, `branding.py`, `app.py` (kernel default). Create `installer/zeta_installer/kernel_repo.py`. Tests: `installer/tests/test_plan.py`

**Interfaces:**
- `KERNELS["zeta"] = ("Zeta (CachyOS, signed, x86-64-v3)", ["kernel-zeta", "kernel-zeta-devel"], "zeta")` first in the dict; third field: COPR name, `None`, or `"zeta"` (the Zeta repo).
- `kernel_repo.REPO_FILE = "/etc/yum.repos.d/zeta-kernel.repo"`, `repo_file() -> str`, `GPG_KEY_PATH`, `SB_CERT_PATH = "/etc/pki/zeta/zeta-secureboot.der"`, `x86_64_v3(ldso_help: str) -> bool` (true iff the text has `x86-64-v3 (supported`), `mok_password() -> str` (8 random digits).
- Default kernel: `zeta` when `x86_64_v3()` of the live system holds, else `fedora`; `validate` rejects `zeta` on a CPU without v3 ("This CPU cannot run the Zeta kernel (needs x86-64-v3)").
- Plan with `kernel == "zeta"`: repo file, GPG key and cert written before the package step; `kernel` added to the packages (Fedora fallback); `zeta-kernel-default.service` written and enabled; when Secure Boot is on (`mokutil --sb-state` on the live system), `kmodgenca -a` and the DKMS key in the chroot, then `mokutil --import CERT AKMODS DKMS --hash-file` with the digits password; the last screen shows that password.

- [ ] **Step 1: tests** `test_zeta_kernel_comes_from_the_zeta_repo_with_fedora_as_fallback`, `test_cpu_without_v3_falls_back_to_fedora` (default and validate), `test_secure_boot_enrols_all_keys_in_one_request`, `test_fedora_stays_default_until_the_key_is_enrolled` (service content: `ConditionPathExists=!/var/lib/zeta/kernel-default-done`, runs `zeta kernel --activate`), `test_no_mok_request_when_secure_boot_is_off`.
- [ ] **Step 2–4:** fail, implement, pass (whole suite green). **Step 5:** commit.

### Task 7: `zeta kernel` for the Zeta kernel

**Files:** Modify `installer/zeta_installer/tools.py`. Test: `installer/tests/test_tools.py`

**Interfaces:**
- Consumes: `kernel_repo` (Task 6).
- `zeta kernel zeta`: refuses without v3; writes repo file/key/cert if missing; under Secure Boot, if `mokutil --test-key CERT` does not say "already enrolled", imports it (prints the digits password) and does not set it default, saying a reboot and confirmation come first; otherwise installs and sets default as other kernels.
- `zeta kernel --activate` (used by the service): if enrolled or SB off and kernel-zeta installed → `grubby --set-default` to the newest zeta kernel, touch `/var/lib/zeta/kernel-default-done`.

- [ ] **Step 1: tests** for each branch above with `FakeShell`.
- [ ] **Step 2–4:** fail, implement, pass. **Step 5:** commit, push.

### Task 8: First release

- [ ] **Step 1:** the owner runs `kernel/keys/make-keys.sh` on their own computer (needs `gh auth login`, `openssl`, `gpg`), which uploads the secrets and commits the public keys.
- [ ] **Step 2:** trigger the workflow by hand; watch it; expect a Release `kernel-*` and `repo/kernel/fedora-45-x86_64/repodata/repomd.xml` on Pages.
- [ ] **Step 3:** in the QEMU VM with OVMF Secure Boot (shim, Zeta key enrolled through MokManager): `dnf install kernel-zeta`, reboot, `uname -r` ends in `.zeta.fc45.x86_64`, `cat /sys/kernel/security/lockdown` shows `[integrity]`, `modprobe btrfs` works, the scythe shows with `plymouth.enable=0`.
- [ ] **Step 4:** rebuild the ISO with the new installer when the owner asks.
