import pytest


@pytest.fixture(autouse=True)
def no_real_lspci(monkeypatch):
    """The installer reads the GPU of the live system; tests must not read the machine they run on."""
    from zeta_installer import gpu
    monkeypatch.setattr(gpu, "lspci", lambda: "")
