from array import array

import pytest

from conflab_db import embedding, material
from conflab_db.errors import NotFound, ValidationError

MODEL = "BAAI/bge-m3"


@pytest.fixture
def slide_ids(world):
    m = material.add_material(world.conn, world.u["org"], world.ta, file_path="f.pdf", sha256="0" * 64, mime="application/pdf")
    return [material.add_slide(world.conn, m["id"], n)["id"] for n in (1, 2)]


def test_round_trip(world, slide_ids):
    embedding.put_embedding(world.conn, "slide", slide_ids[0], MODEL, [0.1, -0.5, 2.0])
    got = embedding.get_embedding(world.conn, "slide", slide_ids[0], MODEL)
    assert got == pytest.approx([0.1, -0.5, 2.0], rel=1e-6)
    row = world.conn.execute("SELECT dim, length(vector) AS n FROM embedding").fetchone()
    assert row == {"dim": 3, "n": 12}


def test_overwrite_same_key(world, slide_ids):
    embedding.put_embedding(world.conn, "slide", slide_ids[0], MODEL, [1.0, 2.0])
    embedding.put_embedding(world.conn, "slide", slide_ids[0], MODEL, [3.0, 4.0, 5.0])
    assert embedding.get_embedding(world.conn, "slide", slide_ids[0], MODEL) == [3.0, 4.0, 5.0]
    assert world.conn.execute("SELECT count(*) AS n FROM embedding").fetchone()["n"] == 1


def test_missing_returns_none(world, slide_ids):
    assert embedding.get_embedding(world.conn, "slide", slide_ids[0], MODEL) is None


def test_targets_must_exist_and_type_must_be_known(world, slide_ids):
    with pytest.raises(NotFound):
        embedding.put_embedding(world.conn, "slide", 9999, MODEL, [1.0])
    with pytest.raises(ValidationError):
        embedding.put_embedding(world.conn, "paragraph", slide_ids[0], MODEL, [1.0])
    with pytest.raises(ValidationError):
        embedding.put_embedding(world.conn, "slide", slide_ids[0], MODEL, [])


def test_abstract_and_profile_targets(world):
    embedding.put_embedding(world.conn, "abstract", world.ta, MODEL, (1.0, 0.0))
    embedding.put_embedding(world.conn, "profile", world.u["attendee"], MODEL, iter([0.5, 0.5]))
    assert embedding.get_embedding(world.conn, "profile", world.u["attendee"], MODEL) == [0.5, 0.5]


def test_iter_embeddings_yields_float32_bytes(world, slide_ids):
    embedding.put_embedding(world.conn, "slide", slide_ids[1], MODEL, [2.0, 2.0])
    embedding.put_embedding(world.conn, "slide", slide_ids[0], MODEL, [1.0, 1.0])
    embedding.put_embedding(world.conn, "slide", slide_ids[0], "other-model", [9.0])
    rows = list(embedding.iter_embeddings(world.conn, "slide", MODEL))
    assert [tid for tid, _ in rows] == slide_ids
    assert list(array("f", rows[0][1])) == [1.0, 1.0]
