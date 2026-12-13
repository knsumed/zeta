# kernel-zeta: the CachyOS kernel for Zeta, signed for Secure Boot.
# Forked from kernel-cachyos-lto.spec of github.com/CachyOS/copr-linux-cachyos (GPL-3.0),
# by the CachyOS team. Zeta's changes: the name and release, kernel/zeta.config, the scythe
# boot logo, vmlinuz signed with sbsign when rpmbuild is given --define "_sb_key FILE"
# and --define "_sb_cert FILE", and the NVIDIA (open, 580xx) and ZFS modules built and signed
# with the kernel. kernel/bump.py updates the version macros below.

# Fedora bits
%define __spec_install_post %{__os_install_post}
%define _build_id_links none
%define _default_patch_fuzz 2
%define _disable_source_fetch 0
%define debug_package %{nil}
%define make_build make %{?_lto_args} %{?_smp_mflags}
%undefine __brp_mangle_shebangs
%undefine _auto_set_build_flags
%undefine _include_frame_pointers

# Linux Kernel Versions
%define _basekver 7.3
%define _stablekver 8
# CachyOS Linux Kernel Release from https://github.com/CachyOS/linux/releases
%define _cachyos_release 1
# Zeta rebuilds of the same CachyOS release: back to 1 on each new release
%define _zeta_build 3
%define _zeta_inputs 72f3d1c59f488c30

%define _rpmver %{version}-%{release}
%define _kver %{_rpmver}.%{_arch}
%define _tarkver %{version}
%define _tag cachyos-%{_tarkver}-%{_cachyos_release}

# Build a minimal a kernel via modprobed.db
# file to reduce build times
%define _build_minimal 0

# Builds the kernel with clang and enables
# ThinLTO
%define _build_lto 1

# Userspace driver versions (RPM Fusion, OpenZFS), followed by bump.py --modules
%define _nv_ver 620.85.02
%define _nv580_ver 580.196.07
%define _zfs_ver 2.4.5
# RPM Fusion's release of xorg-x11-drv-nvidia-580xx-kmodsrc, whose tarball is the 580xx source:
# its packaging only; set it back to RPM Fusion's current one when _nv580_ver changes
%define _nv580_kmodsrc_rel 2.fc45

# The NVIDIA (open, 580xx) and ZFS modules, built with the kernel and signed with its build key
%define _nv_pkg open-gpu-kernel-modules-%{_nv_ver}
%define _nv580_pkg nvidia-580xx-kmod-%{_nv580_ver}
%define _zfs_pkg zfs-%{_zfs_ver}

# Define the tickrate used by the kernel
# Valid values: 100, 250, 300, 500, 600, 750 and 1000
# An invalid value will not fail and continue to use
# 1000Hz tickrate
%define _hz_tick 1000

# Defines the x86_64 ISA level used
# to compile the kernel
# Valid values are 1-4
# An invalid value will continue and use
# x86_64_v3
%define _x86_64_lvl 3

# Define variables for directory paths
# to be used during packaging
%define _kernel_dir /lib/modules/%{_kver}
%define _devel_dir %{_usrsrc}/kernels/%{_kver}

%define _patch_src https://raw.githubusercontent.com/CachyOS/kernel-patches/master/%{_basekver}

%if %{_build_lto}
    # Define build environment variables to build the kernel with clang
    %define _lto_args CC=clang CXX=clang++ LD=ld.lld LLVM=1 LLVM_IAS=1
%endif

%define _module_args KERNEL_UNAME=%{_kver} IGNORE_PREEMPT_RT_PRESENCE=1 SYSSRC=%{_builddir}/linux-%{_tag} SYSOUT=%{_builddir}/linux-%{_tag}

Name:           kernel-zeta
Summary:        The CachyOS kernel for Zeta: BORE, sched-ext, Clang ThinLTO, signed for Secure Boot
Version:        %{_basekver}.%{_stablekver}
Release:        %{_cachyos_release}.%{_zeta_build}.zeta%{?dist}
License:        GPL-2.0-only
URL:            https://github.com/knsumed/zeta

Requires:       kernel-core-uname-r = %{_kver}
Requires:       kernel-modules-uname-r = %{_kver}
Requires:       kernel-modules-core-uname-r = %{_kver}
Provides:       installonlypkg(kernel)

BuildRequires:  bc
BuildRequires:  bison
BuildRequires:  dwarves
BuildRequires:  elfutils-devel
BuildRequires:  flex
BuildRequires:  gcc
BuildRequires:  gettext-devel
BuildRequires:  kmod
BuildRequires:  make
BuildRequires:  openssl
BuildRequires:  openssl-devel
BuildRequires:  perl-Carp
BuildRequires:  perl-devel
BuildRequires:  perl-generators
BuildRequires:  perl-interpreter
BuildRequires:  python3-devel
BuildRequires:  python3-pyyaml
BuildRequires:  python-srpm-macros
BuildRequires:  rust, rust-src, bindgen, rustfmt, clippy
BuildRequires:  clang
BuildRequires:  lld
BuildRequires:  llvm
BuildRequires:  sbsigntools
# NVIDIA's nv-kernel.o; the 580xx source comes in an RPM
BuildRequires:  gcc-c++
BuildRequires:  cpio
BuildRequires:  xz

# Indexes 0-9 are reserved for the kernel, 10-19 for NVIDIA and ZFS
Source0:        https://github.com/CachyOS/linux/archive/refs/tags/%{_tag}.tar.gz
Source1:        https://raw.githubusercontent.com/CachyOS/linux-cachyos/master/linux-cachyos/config
# Zeta: scripts/config arguments, one option per line
Source3:        zeta.config
# Zeta: the scythe, shown instead of Tux on the console
Source4:        logo_zeta_clut224.ppm

%if %{_build_minimal}
# The default modprobed.db provided is used for linux-cachyos CI.
# This should not be used for production and ideally should only be used for compile tests.
# Note that any modprobed.db file is accepted
Source2:        https://raw.githubusercontent.com/Frogging-Family/linux-tkg/master/linux-tkg-config/%{_basekver}/minimal-modprobed.db
%endif

# NVIDIA open; NVIDIA 580xx: RPM Fusion's kmodsrc package, an RPM holding the source tarball; ZFS
Source10:       https://github.com/NVIDIA/open-gpu-kernel-modules/archive/%{_nv_ver}/open-gpu-kernel-modules-%{_nv_ver}.tar.gz
Source11:       https://download1.rpmfusion.org/nonfree/fedora/updates/45/x86_64/x/xorg-x11-drv-nvidia-580xx-kmodsrc-%{_nv580_ver}-%{_nv580_kmodsrc_rel}.x86_64.rpm
Source12:       https://github.com/openzfs/zfs/releases/download/zfs-%{_zfs_ver}/zfs-%{_zfs_ver}.tar.gz

Patch0:         %{_patch_src}/sched/0001-bore-cachy.patch

%if %{_build_lto}
Patch1:         %{_patch_src}/misc/dkms-clang.patch
%endif
# Zeta: lock the kernel down under Secure Boot, as Fedora does
Patch2:         patches/0001-lockdown-in-efi-secure-boot.patch

# CachyOS's NVIDIA patches, as linux-cachyos applies them: 10-14 open, 15-19 580xx
Patch10:        %{_patch_src}/misc/nvidia/0001-fix-dsc-correct-RC-parameter-tables-to-match-VESA-DS.patch
Patch11:        %{_patch_src}/misc/nvidia/0002-fix-dp-add-Bigscreen-Beyond-VR-headset-to-WAR-databa.patch
Patch15:        %{_patch_src}/misc/nvidia-580xx/0001-Enable-atomic-kernel-modesetting-by-default.patch
Patch16:        %{_patch_src}/misc/nvidia-580xx/0002-fix-hw-cursor-kde.patch
Patch17:        %{_patch_src}/misc/nvidia-580xx/0005-uvm-Guard-bottom-half-queue-flush-on-suspend.patch

%description
    The meta package for %{name}.

%prep
%setup -q -b 10 -b 12 -n linux-%{_tag}
%autopatch -p1 -v -M 9

    cp %{SOURCE1} .config

    # Default configs to always enable
    # Enable CACHY sauce and the scheduler
    # used in the default linux-cachyos kernel
    scripts/config -e CACHY -e SCHED_BORE

    # Use SElinux by default
    # https://github.com/sirlucjan/copr-linux-cachyos/pull/1
    scripts/config --set-str CONFIG_LSM lockdown,yama,integrity,selinux,bpf,landlock

    # Do not change the system's hostname
    scripts/config -u DEFAULT_HOSTNAME

    case %{_hz_tick} in
        100|250|300|500|600|750|1000)
            scripts/config -e HZ_%{_hz_tick} --set-val HZ %{_hz_tick};;
        *)
            echo "Invalid tickrate value, using default 1000"
            scripts/config -e HZ_1000 --set-val HZ 1000;;
    esac

    %if %{_x86_64_lvl} < 5 && %{_x86_64_lvl} > 0
        scripts/config --set-val X86_64_VERSION %{_x86_64_lvl}
    %else
        echo "Invalid x86_64 ISA Level. Using x86_64_v3"
        scripts/config --set-val X86_64_VERSION 3
    %endif

    # Enable Secure boot support
    scripts/config -e CONFIG_IMA_SECURE_AND_OR_TRUSTED_BOOT
    scripts/config -e CONFIG_IMA
    scripts/config -e CONFIG_IMA_APPRAISE_BOOTPARAM
    scripts/config -e CONFIG_IMA_APPRAISE
    scripts/config -e CONFIG_IMA_ARCH_POLICY
    

    %if %{_build_lto}
        scripts/config -e LTO_CLANG_THIN
    %endif

    # Zeta's own options (kernel/zeta.config)
    grep -v '^\s*\(#\|$\)' %{SOURCE3} | while read -r opt; do scripts/config $opt; done
    cp %{SOURCE4} drivers/video/logo/logo_linux_clut224.ppm

    %if %{_build_minimal}
        %make_build LSMOD=%{SOURCE2} localmodconfig
    %else
        %make_build olddefconfig
    %endif

    diff -u %{SOURCE1} .config || :

# NVIDIA open
cd %{_builddir}/%{_nv_pkg}
%autopatch -p1 -v -m 10 -M 14
# NVIDIA 580xx: the tarball inside RPM Fusion's kmodsrc package
mkdir -p %{_builddir}/%{_nv580_pkg}
cd %{_builddir}/%{_nv580_pkg}
rpm2cpio %{SOURCE11} | cpio -idm --quiet
tar -xJf usr/share/%{_nv580_pkg}/%{_nv580_pkg}-x86_64.tar.xz
cd kernel
%autopatch -p1 -v -m 15 -M 19

%build
    %make_build EXTRAVERSION=-%{release}.%{_arch} all
    %make_build -C tools/bpf/bpftool vmlinux.h feature-clang-bpf-co-re=1

    # the NVIDIA and ZFS modules, against this tree, with its LLVM toolchain (%%make_build has
    # LLVM=1 LD=ld.lld, which overrides NVIDIA's LD ?= ld)
    echo "Building the NVIDIA open modules..."
    cd %{_builddir}/%{_nv_pkg}
    CFLAGS= CXXFLAGS= LDFLAGS= %make_build %{_module_args} IGNORE_CC_MISMATCH=yes modules
    echo "Building the NVIDIA 580xx modules..."
    cd %{_builddir}/%{_nv580_pkg}/kernel
    CFLAGS= CXXFLAGS= LDFLAGS= %make_build %{_module_args} IGNORE_CC_MISMATCH=yes modules
    echo "Building the ZFS modules..."
    cd %{_builddir}/%{_zfs_pkg}
    CFLAGS= CXXFLAGS= LDFLAGS= ./configure --with-config=kernel KERNEL_LLVM=1 \
        --with-linux=%{_builddir}/linux-%{_tag} --with-linux-obj=%{_builddir}/linux-%{_tag}
    CFLAGS= CXXFLAGS= LDFLAGS= %make_build -C module

%install
    echo "Installing the kernel image..."
    install -Dm644 "$(%make_build -s image_name)" "%{buildroot}%{_kernel_dir}/vmlinuz"
    %if 0%{?_sb_key:1}
        echo "Signing the kernel image for Secure Boot..."
        sbsign --key %{_sb_key} --cert %{_sb_cert} --output vmlinuz.signed "%{buildroot}%{_kernel_dir}/vmlinuz"
        sbverify --cert %{_sb_cert} vmlinuz.signed
        install -m644 vmlinuz.signed "%{buildroot}%{_kernel_dir}/vmlinuz"
    %endif
    zstdmt -19 < Module.symvers > %{buildroot}%{_kernel_dir}/symvers.zst

    echo "Installing kernel modules..."
    ZSTD_CLEVEL=19 %make_build INSTALL_MOD_PATH="%{buildroot}" INSTALL_MOD_STRIP=1 DEPMOD=/doesnt/exist modules_install

    # kbuild installs the NVIDIA and ZFS modules as it does the kernel's: stripped, signed with the
    # kernel's build key (MODULE_SIG_ALL), then compressed. Nothing touches them afterwards.
    echo "Installing the NVIDIA and ZFS modules..."
    ZSTD_CLEVEL=19 %make_build M=%{_builddir}/%{_nv_pkg}/kernel-open INSTALL_MOD_DIR=nvidia INSTALL_MOD_PATH="%{buildroot}" INSTALL_MOD_STRIP=1 DEPMOD=/doesnt/exist modules_install
    ZSTD_CLEVEL=19 %make_build M=%{_builddir}/%{_nv580_pkg}/kernel INSTALL_MOD_DIR=nvidia-580xx INSTALL_MOD_PATH="%{buildroot}" INSTALL_MOD_STRIP=1 DEPMOD=/doesnt/exist modules_install
    ZSTD_CLEVEL=19 %make_build M=%{_builddir}/%{_zfs_pkg}/module INSTALL_MOD_DIR=zfs INSTALL_MOD_PATH="%{buildroot}" INSTALL_MOD_STRIP=1 DEPMOD=/doesnt/exist modules_install
    # kbuild does not stop when it cannot sign an external module: check that each one is signed
    for ko in %{buildroot}%{_kernel_dir}/{nvidia,nvidia-580xx,zfs}/*.ko*; do
        [ -n "$(modinfo -F signer "$ko")" ] || { echo "not signed: $ko" >&2; exit 1; }
    done
    install -Dt %{buildroot}%{_defaultlicensedir}/%{name}-nvidia-open -m644 %{_builddir}/%{_nv_pkg}/COPYING
    # the kmodsrc tarball has no licence file for the modules themselves: say where it is
    install -dm755 %{buildroot}%{_defaultlicensedir}/%{name}-nvidia-580xx
    cat > %{buildroot}%{_defaultlicensedir}/%{name}-nvidia-580xx/LICENSE <<'NV580'
The NVIDIA 580xx kernel modules are built from NVIDIA's source as RPM Fusion packages it
(xorg-x11-drv-nvidia-580xx-kmodsrc). The source files carry their own licence notices (MIT,
or dual MIT/GPL); nvidia.ko and nvidia-modeset.ko also link NVIDIA's binary objects, under the
NVIDIA Software License shipped with xorg-x11-drv-nvidia-580xx
(/usr/share/licenses/xorg-x11-drv-nvidia-580xx/LICENSE): redistributable, no modification
permitted.
NV580
    install -Dt %{buildroot}%{_defaultlicensedir}/%{name}-zfs -m644 %{_builddir}/%{_zfs_pkg}/LICENSE %{_builddir}/%{_zfs_pkg}/NOTICE

    echo "Installing files for the development package..."
    install -Dt %{buildroot}%{_devel_dir} -m644 .config Makefile Module.symvers System.map tools/bpf/bpftool/vmlinux.h
    cp .config %{buildroot}%{_kernel_dir}/config
    cp System.map %{buildroot}%{_kernel_dir}/System.map
    cp --parents `find  -type f -name "Makefile*" -o -name "Kconfig*"` %{buildroot}%{_devel_dir}
    # out-of-tree modules (akmods, DKMS) build with the LLVM toolchain the kernel was built with:
    # its ThinLTO objects are LLVM bitcode, which GNU ld cannot link. NVIDIA's makefile passes
    # LD=ld on the command line: replace it, and keep it out of the sub-makes.
    cat - %{buildroot}%{_devel_dir}/Makefile > Makefile.zeta <<'ZETA_MK'
LLVM ?= 1
ifneq ($(M)$(KBUILD_EXTMOD),)
ifeq ($(LD),ld)
override LD := ld.lld
MAKEOVERRIDES := $(filter-out LD=%%,$(MAKEOVERRIDES))
endif
endif
ZETA_MK
    install -m644 Makefile.zeta %{buildroot}%{_devel_dir}/Makefile
    rm -rf %{buildroot}%{_devel_dir}/scripts
    rm -rf %{buildroot}%{_devel_dir}/include
    cp -a scripts %{buildroot}%{_devel_dir}
    rm -rf %{buildroot}%{_devel_dir}/scripts/tracing
    rm -f %{buildroot}%{_devel_dir}/scripts/spdxcheck.py

    # The cp commands below are needed for parity with Fedora's packaging
    # Install files that are needed for `make scripts` to succeed
    cp -a --parents security/selinux/include/classmap.h %{buildroot}%{_devel_dir}
    cp -a --parents security/selinux/include/initial_sid_to_string.h %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/tools/be_byteshift.h %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/tools/le_byteshift.h %{buildroot}%{_devel_dir}

    # Install files that are needed for `make prepare` to succeed -- Generic
    cp -a --parents tools/include/linux/compiler* %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/linux/types.h %{buildroot}%{_devel_dir}
    cp -a --parents tools/build/Build.include %{buildroot}%{_devel_dir}
    cp --parents tools/build/fixdep.c %{buildroot}%{_devel_dir}
    cp --parents tools/objtool/sync-check.sh %{buildroot}%{_devel_dir}
    cp -a --parents tools/bpf/resolve_btfids %{buildroot}%{_devel_dir}

    cp --parents security/selinux/include/policycap_names.h %{buildroot}%{_devel_dir}
    cp --parents security/selinux/include/policycap.h %{buildroot}%{_devel_dir}

    cp -a --parents tools/include/asm %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/asm-generic %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/linux %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/uapi/asm %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/uapi/asm-generic %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/uapi/linux %{buildroot}%{_devel_dir}
    cp -a --parents tools/include/vdso %{buildroot}%{_devel_dir}
    cp --parents tools/scripts/utilities.mak %{buildroot}%{_devel_dir}
    cp -a --parents tools/lib/subcmd %{buildroot}%{_devel_dir}
    cp --parents tools/lib/*.c %{buildroot}%{_devel_dir}
    cp --parents tools/objtool/*.[ch] %{buildroot}%{_devel_dir}
    cp --parents tools/objtool/Build %{buildroot}%{_devel_dir}
    cp --parents tools/objtool/include/objtool/*.h %{buildroot}%{_devel_dir}
    cp -a --parents tools/lib/bpf %{buildroot}%{_devel_dir}
    cp --parents tools/lib/bpf/Build %{buildroot}%{_devel_dir}

    # Misc headers
    cp -a --parents arch/x86/include %{buildroot}%{_devel_dir}
    cp -a --parents tools/arch/x86/include %{buildroot}%{_devel_dir}
    cp -a include %{buildroot}%{_devel_dir}/include
    cp -a sound/soc/sof/sof-audio.h %{buildroot}%{_devel_dir}/sound/soc/sof
    cp -a tools/objtool/objtool %{buildroot}%{_devel_dir}/tools/objtool/
    cp -a tools/objtool/fixdep %{buildroot}%{_devel_dir}/tools/objtool/

    # Install files that are needed for `make prepare` to succeed -- for x86_64
    cp -a --parents arch/x86/entry/syscalls/syscall_32.tbl %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/entry/syscalls/syscall_64.tbl %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/tools/relocs_32.c %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/tools/relocs_64.c %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/tools/relocs.c %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/tools/relocs_common.c %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/tools/relocs.h %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/purgatory/purgatory.c %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/purgatory/stack.S %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/purgatory/setup-x86_64.S %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/purgatory/entry64.S %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/boot/string.h %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/boot/string.c %{buildroot}%{_devel_dir}
    cp -a --parents arch/x86/boot/ctype.h %{buildroot}%{_devel_dir}

    cp -a --parents scripts/syscalltbl.sh %{buildroot}%{_devel_dir}
    cp -a --parents scripts/syscallhdr.sh %{buildroot}%{_devel_dir}

    cp -a --parents tools/arch/x86/include/asm %{buildroot}%{_devel_dir}
    cp -a --parents tools/arch/x86/include/uapi/asm %{buildroot}%{_devel_dir}
    cp -a --parents tools/objtool/arch/x86/lib %{buildroot}%{_devel_dir}
    cp -a --parents tools/arch/x86/lib/ %{buildroot}%{_devel_dir}
    cp -a --parents tools/arch/x86/tools/gen-insn-attr-x86.awk %{buildroot}%{_devel_dir}
    cp -a --parents tools/objtool/arch/x86/ %{buildroot}%{_devel_dir}

    # Final cleanups ala Fedora
    echo "Cleaning up development files..."
    find %{buildroot}%{_devel_dir}/scripts \( -iname "*.o" -o -iname "*.cmd" \) -exec rm -f {} +
    find %{buildroot}%{_devel_dir}/tools \( -iname "*.o" -o -iname "*.cmd" \) -exec rm -f {} +
    touch -r %{buildroot}%{_devel_dir}/Makefile \
        %{buildroot}%{_devel_dir}/include/generated/uapi/linux/version.h \
        %{buildroot}%{_devel_dir}/include/config/auto.conf

    # These links will be owned by the modules package, creating a broken
    # link unless the -devel package is installed. why??
    rm -rf %{buildroot}%{_kernel_dir}/build
    ln -s %{_devel_dir} %{buildroot}%{_kernel_dir}/build
    ln -s %{_kernel_dir}/build %{buildroot}%{_kernel_dir}/source

    # Zeta: MGLRU thrashing protection keeps the last second's working set in memory, so the
    # desktop stays responsive when RAM is nearly full (le9 does not apply to this tree).
    install -dm755 %{buildroot}%{_tmpfilesdir}
    echo "w /sys/kernel/mm/lru_gen/min_ttl_ms - - - - 1000" > %{buildroot}%{_tmpfilesdir}/kernel-zeta.conf

    # Create stub initramfs to inflate disk space requirements.
    # This should hopefully prevent some initramfs failures due to
    # insufficient space in /boot (#bz #530778)
    # 90 seems to be a safe value nowadays. It is slightly inflated than the
    # measured average to also account for installed vmlinuz in /boot
    echo "Creating stub initramfs..."
    install -dm755 %{buildroot}/boot
    dd if=/dev/zero of=%{buildroot}/boot/initramfs-%{_kver}.img bs=1M count=90

%package core
Summary:        The kernel-zeta image (vmlinuz) and its scriptlets
AutoReq:        no
Conflicts:      xfsprogs < 4.3.0-1
Conflicts:      xorg-x11-drv-vmmouse < 13.0.99
Provides:       kernel = %{_rpmver}
Provides:       kernel-core-uname-r = %{_kver}
Provides:       kernel-uname-r = %{_kver}
Provides:       installonlypkg(kernel)
Requires:       kernel-modules-uname-r = %{_kver}
Requires(pre):  /usr/bin/kernel-install
Requires(pre):  coreutils
Requires(pre):  dracut >= 027
Requires(pre):  systemd >= 203-2
Requires(pre):  ((linux-firmware >= 20150904-56.git6ebf5d57) if linux-firmware)
Requires(preun):systemd >= 200
Recommends:     linux-firmware

%description core
    The kernel package contains the Linux kernel (vmlinuz), the core of any
    Linux operating system.  The kernel handles the basic functions
    of the operating system: memory allocation, process allocation, device
    input and output, etc.

%post core
    mkdir -p %{_localstatedir}/lib/rpm-state/%{name}
    touch %{_localstatedir}/lib/rpm-state/%{name}/installing_core_%{_kver}

%posttrans core
    rm -f %{_localstatedir}/lib/rpm-state/%{name}/installing_core_%{_kver}
    if [ ! -e /run/ostree-booted ]; then
        # rpm-ostree 2026.1 runs dracut before depmod for third-party kernels,
        # so ensure modules.dep exists before kernel-install invokes dracut.
        depmod -a %{_kver}
        /bin/kernel-install add %{_kver} %{_kernel_dir}/vmlinuz || exit $?
        if [[ ! -e "/boot/symvers-%{_kver}.zst" ]]; then
            cp "%{_kernel_dir}/symvers.zst" "/boot/symvers-%{_kver}.zst"
            if command -v restorecon &>/dev/null; then
                restorecon "/boot/symvers-%{_kver}.zst"
            fi
        fi
    fi

%preun core
    /bin/kernel-install remove %{_kver} || exit $?
    if [ -x /usr/sbin/weak-modules ]; then
        /usr/sbin/weak-modules --remove-kernel %{_kver} || exit $?
    fi

%files core
    %license COPYING
    %ghost %attr(0600, root, root) /boot/initramfs-%{_kver}.img
    %ghost %attr(0644, root, root) /boot/symvers-%{_kver}.zst
    %{_kernel_dir}/vmlinuz
    %{_kernel_dir}/modules.builtin
    %{_kernel_dir}/modules.builtin.modinfo
    %{_kernel_dir}/symvers.zst
    %{_kernel_dir}/config
    %{_kernel_dir}/System.map
    %{_tmpfilesdir}/kernel-zeta.conf

%package modules
Summary:        Kernel modules package for %{name}
Provides:       kernel-modules = %{_rpmver}
Provides:       kernel-modules-core = %{_rpmver}
Provides:       kernel-modules-extra = %{_rpmver}
Provides:       kernel-modules-uname-r = %{_kver}
Provides:       kernel-modules-core-uname-r = %{_kver}
Provides:       kernel-modules-extra-uname-r = %{_kver}
Provides:       v4l2loopback-kmod = 0.14.0
Provides:       installonlypkg(kernel-module)
Requires:       kernel-uname-r = %{_kver}

%description modules
    This package provides kernel modules for the %{name}-core kernel package.

%post modules
    if [ ! -f %{_localstatedir}/lib/rpm-state/%{name}/installing_core_%{_kver} ]; then
        mkdir -p %{_localstatedir}/lib/rpm-state/%{name}
        touch %{_localstatedir}/lib/rpm-state/%{name}/need_to_run_dracut_%{_kver}
    fi

%posttrans modules
    rm -f %{_localstatedir}/lib/rpm-state/%{name}/need_to_run_dracut_%{_kver}
    /sbin/depmod -a %{_kver}
    if [ ! -e /run/ostree-booted ]; then
        if [ -f %{_localstatedir}/lib/rpm-state/%{name}/need_to_run_dracut_%{_kver} ]; then
            echo "Running: dracut -f --kver %{_kver}"
            dracut -f --kver "%{_kver}" || exit $?
        fi
    fi

%files modules
    %dir %{_kernel_dir}
    %{_kernel_dir}/modules.order
    %{_kernel_dir}/build
    %{_kernel_dir}/source
    %{_kernel_dir}/kernel

%package devel
Summary:        Development package for building kernel modules to match %{name}
Provides:       kernel-devel = %{_rpmver}
Provides:       kernel-devel-uname-r = %{_kver}
Provides:       installonlypkg(kernel)
AutoReqProv:    no
Requires(pre):  findutils
Requires:       findutils
Requires:       perl-interpreter
Requires:       openssl-devel
Requires:       elfutils-libelf-devel
Requires:       bison
Requires:       flex
Requires:       make

%if %{_build_lto}
Requires:       clang
Requires:       lld
Requires:       llvm
%else
Requires:       gcc
%endif

%description devel
    This package provides kernel headers and makefiles sufficient to build modules against %{name}.

%post devel
    if [ -f /etc/sysconfig/kernel ]; then
        . /etc/sysconfig/kernel || exit $?
    fi
    if [ "$HARDLINK" != "no" -a -x /usr/bin/hardlink -a ! -e /run/ostree-booted ]; then
        (cd /usr/src/kernels/%{_kver} &&
        /usr/bin/find . -type f | while read f; do
            hardlink -c /usr/src/kernels/*%{?dist}.*/$f $f > /dev/null
        done;
        )
    fi

%files devel
    %{_devel_dir}

%package devel-matched
Summary:        Meta package to install matching core and devel packages for %{name}
Provides:       kernel-devel-matched = %{_rpmver}
Requires:       %{name}-core = %{_rpmver}
Requires:       %{name}-devel = %{_rpmver}

%description devel-matched
    This meta package is used to install matching core and devel packages for %{name}.

%files devel-matched

%package nvidia-open
Summary:        NVIDIA %{_nv_ver} open kernel modules (Turing and newer) for %{name}
License:        MIT AND GPL-2.0-only
Provides:       nvidia-kmod = 3:%{_nv_ver}
Provides:       installonlypkg(kernel-module)
Requires:       %{name}-core = %{_rpmver}
Conflicts:      akmod-nvidia
Conflicts:      %{name}-nvidia-580xx = %{_rpmver}
Recommends:     xorg-x11-drv-nvidia >= 3:%{_nv_ver}

%description nvidia-open
    NVIDIA's open kernel modules %{_nv_ver} (Turing and newer GPUs), built with %{name} and
    signed with its build key, for RPM Fusion's xorg-x11-drv-nvidia %{_nv_ver}.

%post nvidia-open
    /sbin/depmod -a %{_kver}

%postun nvidia-open
    /sbin/depmod -a %{_kver} 2>/dev/null || :

%files nvidia-open
    %license %{_defaultlicensedir}/%{name}-nvidia-open/COPYING
    %{_kernel_dir}/nvidia

%package nvidia-580xx
Summary:        NVIDIA %{_nv580_ver} kernel modules (Maxwell, Pascal, Volta) for %{name}
License:        Redistributable, no modification permitted
Provides:       nvidia-kmod = 3:%{_nv580_ver}
Provides:       nvidia-580xx-kmod = 3:%{_nv580_ver}
Provides:       installonlypkg(kernel-module)
Requires:       %{name}-core = %{_rpmver}
Conflicts:      akmod-nvidia
Conflicts:      akmod-nvidia-580xx
Conflicts:      %{name}-nvidia-open = %{_rpmver}
Recommends:     xorg-x11-drv-nvidia-580xx >= 3:%{_nv580_ver}

%description nvidia-580xx
    NVIDIA's 580xx kernel modules %{_nv580_ver} (Maxwell, Pascal and Volta GPUs), built with
    %{name} and signed with its build key, for RPM Fusion's xorg-x11-drv-nvidia-580xx %{_nv580_ver}.

%post nvidia-580xx
    /sbin/depmod -a %{_kver}

%postun nvidia-580xx
    /sbin/depmod -a %{_kver} 2>/dev/null || :

%files nvidia-580xx
    %license %{_defaultlicensedir}/%{name}-nvidia-580xx/LICENSE
    %{_kernel_dir}/nvidia-580xx

%package zfs
Summary:        OpenZFS %{_zfs_ver} kernel modules for %{name}
License:        CDDL-1.0
Provides:       zfs-kmod = %{_zfs_ver}
Provides:       installonlypkg(kernel-module)
Requires:       %{name}-core = %{_rpmver}
Conflicts:      zfs-dkms
Recommends:     zfs = %{_zfs_ver}

%description zfs
    The OpenZFS %{_zfs_ver} kernel modules, built with %{name} and signed with its build key,
    for the OpenZFS repository's zfs %{_zfs_ver}.

%post zfs
    /sbin/depmod -a %{_kver}

%postun zfs
    /sbin/depmod -a %{_kver} 2>/dev/null || :

%files zfs
    %license %{_defaultlicensedir}/%{name}-zfs/LICENSE
    %license %{_defaultlicensedir}/%{name}-zfs/NOTICE
    %{_kernel_dir}/zfs

%files
