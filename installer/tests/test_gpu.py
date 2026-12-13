from zeta_installer import gpu


def pci(tmp_path, *devs):
    """A fake /sys/bus/pci/devices: (class, vendor, device) per entry."""
    for n, (cls, ven, dev) in enumerate(devs):
        d = tmp_path / f"0000:0{n}:00.0"
        d.mkdir(parents=True)
        for name, v in (("class", cls), ("vendor", ven), ("device", dev)):
            (d / name).write_text(v + "\n")
    return tmp_path


INTEL = ("0x030000", "0x8086", "0xa7a0")
AMD = ("0x030000", "0x1002", "0x73df")
NV_3D = ("0x030200", "0x10de", "0x28e0")
NV_AUDIO = ("0x040300", "0x10de", "0x22ba")


def ids(tmp_path, *devs):
    return gpu.nvidia_ids(pci(tmp_path, *devs))


def test_gpu_choice(tmp_path):
    assert gpu.nvidia(ids(tmp_path / "a", INTEL)) is None
    assert gpu.nvidia(ids(tmp_path / "b", AMD)) is None
    assert gpu.nvidia(ids(tmp_path / "c")) is None            # empty tree
    assert gpu.nvidia(ids(tmp_path / "d", INTEL, NV_3D, NV_AUDIO)) == "open"   # hybrid: NVIDIA decides
    assert ids(tmp_path / "e", INTEL, NV_AUDIO) == []          # the HDMI audio function is not a GPU
    assert gpu.nvidia(["1c82"], {"1c82"}, {"2684"}) == "580xx"
    assert gpu.nvidia(["2684"], {"1c82"}, {"2684"}) == "open"
    assert gpu.nvidia(["1c82", "2684"], {"1c82"}, {"2684"}) == "580xx"
    # the real lists
    assert gpu.nvidia(["1c82"]) == "580xx"      # GTX 1050 Ti, Pascal
    assert gpu.nvidia(["2684"]) == "open"       # RTX 4090
    assert gpu.nvidia(["1180"]) is None         # GTX 680, Kepler: nouveau
    assert gpu.nvidia(["ffff"]) is None         # unknown id
    assert gpu.nvidia(["2684"] + ["1180"]) == "open"


def test_unreadable_pci_bus(tmp_path):
    assert gpu.nvidia_ids(tmp_path / "missing") is None


def test_noopen_list_loads():
    assert len(gpu.NOOPEN) >= 100 and len(gpu.OPEN) >= 100
    for lst in (gpu.NOOPEN, gpu.OPEN):
        assert all(len(i) == 4 and i == i.lower() and int(i, 16) >= 0 for i in lst)
    assert "1c82" in gpu.NOOPEN and "2684" in gpu.OPEN and not gpu.NOOPEN & gpu.OPEN


def test_packages_per_kernel():
    assert gpu.nvidia_packages(None, "zeta") == []
    assert gpu.nvidia_packages("open", "zeta") == ["xorg-x11-drv-nvidia", "xorg-x11-drv-nvidia-cuda",
                                                   "kernel-zeta-nvidia-open"]
    assert gpu.nvidia_packages("580xx", "zeta") == ["xorg-x11-drv-nvidia-580xx", "xorg-x11-drv-nvidia-580xx-cuda",
                                                    "kernel-zeta-nvidia-580xx"]
    assert gpu.nvidia_packages("open", "fedora") == ["xorg-x11-drv-nvidia", "xorg-x11-drv-nvidia-cuda", "akmod-nvidia"]
    assert gpu.nvidia_packages("580xx", "lts")[-1] == "akmod-nvidia-580xx"
