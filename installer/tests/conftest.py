import pytest


@pytest.fixture(autouse=True)
def no_real_pci(monkeypatch):
    """The installer reads the GPU of the live system; tests must not read the machine they run on."""
    from zeta_installer import gpu
    real = gpu.nvidia_ids
    monkeypatch.setattr(gpu, "nvidia_ids", lambda sysfs=None: real(sysfs) if sysfs else [])


@pytest.fixture(autouse=True)
def no_real_versions(monkeypatch):
    """Planning an install must not fetch versions.json from the network."""
    from zeta_installer import versionlock
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: None)
