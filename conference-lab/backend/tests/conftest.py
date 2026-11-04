import pytest

from conflab_db import open_db


@pytest.fixture
def conn():
    c = open_db(":memory:")
    yield c
    c.close()
