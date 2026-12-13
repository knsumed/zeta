from zeta_installer import gpu

INTEL = "00:02.0 VGA compatible controller [0300]: Intel Corporation Raptor Lake-S [8086:a7a0] (rev 04)\n"
NV_1050 = "01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GP107 [GeForce GTX 1050 Ti] [10de:1c82] (rev a1)\n"
NV_4090 = "01:00.0 VGA compatible controller [0300]: NVIDIA Corporation AD102 [GeForce RTX 4090] [10de:2684] (rev a1)\n"
NV_3D = "01:00.0 3D controller [0302]: NVIDIA Corporation AD107M [10de:28e0] (rev a1)\n"
AMD = "03:00.0 VGA compatible controller [0300]: Advanced Micro Devices [AMD/ATI] Navi 21 [1002:73df]\n"
NV_AUDIO = "01:00.1 Audio device [0403]: NVIDIA Corporation Device [10de:22ba]\n"


def test_gpu_choice():
    assert gpu.nvidia(INTEL) is None
    assert gpu.nvidia(AMD) is None
    assert gpu.nvidia("") is None
    assert gpu.nvidia(NV_1050, {"1c82"}) == "580xx"
    assert gpu.nvidia(NV_4090, {"1c82"}) == "open"
    assert gpu.nvidia(NV_1050) == "580xx"          # with the real list
    assert gpu.nvidia(INTEL + NV_3D) == "open"      # hybrid laptop: the NVIDIA side decides
    assert gpu.nvidia(AMD + NV_1050, {"1c82"}) == "580xx"
    assert gpu.nvidia(NV_AUDIO) is None             # the HDMI audio function is not a GPU


def test_noopen_list_loads():
    assert len(gpu.NOOPEN) >= 100
    assert all(len(i) == 4 and i == i.lower() and int(i, 16) >= 0 for i in gpu.NOOPEN)
    assert "1c82" in gpu.NOOPEN


def test_packages_per_kernel():
    assert gpu.nvidia_packages(None, "zeta") == []
    assert gpu.nvidia_packages("open", "zeta") == ["xorg-x11-drv-nvidia", "xorg-x11-drv-nvidia-cuda",
                                                   "kernel-zeta-nvidia-open"]
    assert gpu.nvidia_packages("580xx", "zeta") == ["xorg-x11-drv-nvidia-580xx", "xorg-x11-drv-nvidia-580xx-cuda",
                                                    "kernel-zeta-nvidia-580xx"]
    assert gpu.nvidia_packages("open", "fedora") == ["xorg-x11-drv-nvidia", "xorg-x11-drv-nvidia-cuda", "akmod-nvidia"]
    assert gpu.nvidia_packages("580xx", "lts")[-1] == "akmod-nvidia-580xx"
