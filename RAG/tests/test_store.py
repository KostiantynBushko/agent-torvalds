"""The store: a matrix, a list of chunks, and the disagreement between them.

Brute-force cosine is arithmetic that can be checked by hand, and most of these
tests check it by hand: three vectors whose order under a query is known without
running a model.  The rest is the failure that matters — a file of the index that
is half of itself, which must be refused rather than searched.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from RAG import Chunk, NumpyStore, StoreFormat
from RAG.errors import IndexCorrupt


def _chunk(name: str, text: str = "text") -> Chunk:
    """Return a chunk of one line with a hash that names it."""
    return Chunk(path=name, start_line=1, end_line=1, text=text, hash=name)


def test_a_store_round_trips_through_a_directory(tmp_path: Path) -> None:
    """What was saved is what is loaded: the chunks, their order and the numbers."""
    chunks = [_chunk("a.py"), _chunk("b.py"), _chunk("c.py")]
    vectors = np.asarray([[1.0, 0.0], [0.0, 1.0], [0.7, 0.7]], dtype=np.float32)
    store = NumpyStore(2, chunks=chunks, vectors=vectors)

    store.save(tmp_path)
    loaded = NumpyStore.load(tmp_path)

    assert [one.path for one in loaded.chunks] == ["a.py", "b.py", "c.py"]
    assert loaded.dimensions == 2
    assert np.allclose(loaded.vectors, vectors)


def test_the_nearest_chunk_comes_first_by_cosine(tmp_path: Path) -> None:
    """The order under ``[1, 0]`` is arithmetic: 1, then 0.707, then 0."""
    chunks = [_chunk("east"), _chunk("north"), _chunk("north-east")]
    vectors = np.asarray([[1.0, 0.0], [0.0, 1.0], [0.7, 0.7]], dtype=np.float32)
    store = NumpyStore(2, chunks=chunks, vectors=vectors)

    hits = store.search([1.0, 0.0], 3)

    assert [one.path for one in hits] == ["east", "north-east", "north"]
    assert hits[0].score == pytest.approx(1.0, abs=1e-6)
    assert hits[1].score == pytest.approx(0.7071, abs=1e-3)
    assert hits[2].score == pytest.approx(0.0, abs=1e-6)


def test_a_query_returns_at_most_the_store_holds() -> None:
    """``k`` larger than the store is not an error: there is nothing more to give."""
    store = NumpyStore(2, chunks=[_chunk("only")], vectors=[[1.0, 0.0]])

    assert len(store.search([1.0, 0.0], 10)) == 1
    assert store.search([1.0, 0.0], 0) == []


def test_a_zero_vector_scores_zero_and_does_not_divide_by_zero() -> None:
    """A chunk of punctuation has no direction to be near anything."""
    store = NumpyStore(2, chunks=[_chunk("empty")], vectors=[[0.0, 0.0]])

    hits = store.search([1.0, 0.0], 1)

    assert hits[0].score == pytest.approx(0.0)


def test_adding_a_chunk_appends_its_row() -> None:
    """``add`` is how a later phase grows the store without rebuilding it."""
    store = NumpyStore(2)
    store.add([_chunk("a.py")], [[1.0, 0.0]])
    store.add([_chunk("b.py")], [[0.0, 1.0]])

    assert [one.path for one in store.chunks] == ["a.py", "b.py"]
    assert store.vectors.shape == (2, 2)
    assert store.search([0.0, 1.0], 1)[0].path == "b.py"


def test_a_truncated_matrix_is_corrupt_and_not_short(tmp_path: Path) -> None:
    """A store that quietly keeps the rows it could read answers the wrong questions."""
    store = NumpyStore(2, chunks=[_chunk("a.py"), _chunk("b.py")], vectors=[[1.0, 0.0], [0.0, 1.0]])
    store.save(tmp_path)

    vectors = tmp_path / StoreFormat.VECTORS
    raw = vectors.read_bytes()
    vectors.write_bytes(raw[: len(raw) // 2])

    with pytest.raises(IndexCorrupt) as raised:
        NumpyStore.load(tmp_path)
    assert raised.value.path == StoreFormat.VECTORS


def test_rows_that_disagree_with_the_chunks_are_corrupt(tmp_path: Path) -> None:
    """Two files of one index must describe one index."""
    store = NumpyStore(2, chunks=[_chunk("a.py"), _chunk("b.py")], vectors=[[1.0, 0.0], [0.0, 1.0]])
    store.save(tmp_path)

    chunks = tmp_path / StoreFormat.CHUNKS
    chunks.write_text(chunks.read_text(encoding="utf-8").splitlines(keepends=True)[0], encoding="utf-8")

    with pytest.raises(IndexCorrupt) as raised:
        NumpyStore.load(tmp_path)
    assert raised.value.path == StoreFormat.VECTORS
    assert "1 chunks" in raised.value.reason


def test_a_line_that_is_not_a_chunk_is_corrupt(tmp_path: Path) -> None:
    """The format is the format: a line that is not JSON is refused, with its number."""
    store = NumpyStore(1, chunks=[_chunk("a.py")], vectors=[[1.0]])
    store.save(tmp_path)
    (tmp_path / StoreFormat.CHUNKS).write_text("{not json}\n", encoding="utf-8")

    with pytest.raises(IndexCorrupt) as raised:
        NumpyStore.load(tmp_path)
    assert "line 1" in raised.value.reason


def test_a_missing_file_is_corrupt(tmp_path: Path) -> None:
    """An index that lost a file is missing, not empty."""
    with pytest.raises(IndexCorrupt):
        NumpyStore.load(tmp_path)


def test_the_wrong_number_of_vectors_is_a_caller_bug() -> None:
    """A shape that never came off disk is a ``ValueError``, not a corrupt index."""
    with pytest.raises(ValueError):
        NumpyStore(2, chunks=[_chunk("a.py"), _chunk("b.py")], vectors=[[1.0, 0.0]])
    with pytest.raises(ValueError):
        NumpyStore(2).search([1.0, 0.0, 0.0], 1)
