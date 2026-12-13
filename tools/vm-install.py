#!/usr/bin/env python3
"""Unattended test install from the live ISO, for tools/vm-test.md: the installer's own plan, with
the questions answered as the TUI does by default (machine checks included), console only.

    python3 vm-install.py [--installer DIR] [--kernel-repo URL] [--disk /dev/vda]

--installer: a directory holding a zeta_installer package to use instead of the ISO's.
--kernel-repo: a dnf baseurl for kernel-zeta in place of the published one (a local test build).
ERASES THE DISK. Test machines only.
"""
import argparse
import sys

p = argparse.ArgumentParser()
p.add_argument("--installer")
p.add_argument("--kernel-repo")
p.add_argument("--disk", default="/dev/vda")
args = p.parse_args()
if args.installer:
    sys.path.insert(0, args.installer)
from zeta_installer import app, config, gpu, install, kernel_repo  # noqa: E402

print("installer:", install.__file__)
if args.kernel_repo:
    published = kernel_repo.repo_file
    kernel_repo.repo_file = lambda: published().replace(
        "https://knsumed.github.io/zeta/repo/kernel/fedora-$releasever-x86_64/", args.kernel_repo)

cfg = dict(config.DEFAULTS)
help_text = kernel_repo.ldso_help()
cfg["cpu_v3"] = kernel_repo.x86_64_v3(help_text)
cfg["kernel"] = kernel_repo.default_kernel(help_text)
cfg["secure_boot"] = kernel_repo.live_secure_boot()
cfg["mok_password"] = kernel_repo.mok_password()
ids = gpu.nvidia_ids()
cfg["nvidia"], cfg["nvidia_seen"], cfg["nvidia_unread"] = gpu.nvidia(ids), bool(ids), ids is None
cfg.update(disk=args.disk, username="ana", password="zeta1234", repos="rpmfusion", desktop="none")
print(f"detected: cpu_v3={cfg['cpu_v3']} kernel={cfg['kernel']} secure_boot={cfg['secure_boot']} nvidia={cfg['nvidia']}")
errs = install.validate(cfg)
if errs:
    sys.exit("invalid: " + "; ".join(errs))
try:
    install.run(cfg, print, lambda a, b: None, dry_run=False)
except Exception as ex:
    sys.exit(f"ERROR: {ex}")
for notice in (app.mok_notice(cfg), app.nvidia_notice(cfg)):
    if notice:
        print(notice)
print("INSTALL-OK")
