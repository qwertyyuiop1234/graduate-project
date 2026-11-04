import pytest

from conflab_db import open_db


@pytest.fixture
def conn():
    c = open_db(":memory:")
    yield c
    c.close()


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    """Real scrypt cost (n=2**14) makes each hash ~50ms. Tests use a tiny cost."""
    from conflab_db import auth
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
