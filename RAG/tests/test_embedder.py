"""The fixture embedder: deterministic, declared, and lexical by construction.

What is worth proving here is not retrieval quality — a hashed histogram has none
to prove — but the three properties the rest of the module leans on: the same
text gives the same vector in another process, the count and the order of the
vectors are the contract, and a text with no token is the zero vector rather than
an exception.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from RAG import HashEmbedder, Settings, embedder_for, embedder_named
from RAG.errors import ProjectRagError


def test_the_name_is_the_one_the_settings_compute() -> None:
    """The index records a name, and there is one place that computes it."""
    assert HashEmbedder().name == Settings(embedder="hash").embedder_name
    assert embedder_for(Settings(embedder="hash")).name == HashEmbedder.name
    assert embedder_named(HashEmbedder.name).name == HashEmbedder.name


def test_the_name_of_the_model_is_refused_by_name() -> None:
    """Phase C is not implemented, and a build says so instead of half-failing."""
    with pytest.raises(ProjectRagError) as raised:
        embedder_for(Settings(embedder="ollama"))
    assert "phase C" in raised.value.message

    with pytest.raises(ProjectRagError):
        embedder_named("ollama:nomic-embed-text")


def test_a_vector_has_the_declared_length_and_unit_length() -> None:
    """``dimensions`` is a declaration the store and the matrix are sized by."""
    embedder = HashEmbedder()
    vector = embedder.embed(["the window is a thousand characters"])[0]

    assert len(vector) == embedder.dimensions == 256
    assert sum(value * value for value in vector) == pytest.approx(1.0)


def test_a_text_with_no_token_is_the_zero_vector() -> None:
    """Punctuation resembles nothing, which is a fact about the text."""
    embedder = HashEmbedder()
    vector = embedder.one("--- !! ,, ;")

    assert len(vector) == embedder.dimensions
    assert set(vector) == {0.0}


def test_batching_preserves_order() -> None:
    """A caller pairs the result with its own list by position, not by content."""
    embedder = HashEmbedder()
    texts = ["alpha", "beta", "gamma delta", ""]

    batched = embedder.embed(texts)
    assert batched == [embedder.one(text) for text in texts]
    assert batched[0] != batched[1]


def test_the_same_text_gives_the_same_vector_in_another_process() -> None:
    """Determinism across runs and processes: ``hash()`` and ``random`` are absent."""
    code = (
        "from RAG import HashEmbedder\n"
        "vector = HashEmbedder().one('the retry loop backs off')\n"
        "print(','.join(f'{value:.9f}' for value in vector))\n"
    )
    root = Path(__file__).resolve().parents[2]

    first = subprocess.run(
        [sys.executable, "-c", code], cwd=str(root), capture_output=True, text=True, timeout=120, check=False
    )
    second = subprocess.run(
        [sys.executable, "-c", code], cwd=str(root), capture_output=True, text=True, timeout=120, check=False
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout
    assert first.stdout.strip() != ""


def test_two_texts_that_share_a_token_are_closer_than_two_that_do_not() -> None:
    """The property the offline suite rests on: a rare identifier finds its file."""
    embedder = HashEmbedder()
    query = embedder.one("window overlap")
    neighbour = embedder.one("the overlap of the window is a hundred characters")
    stranger = embedder.one("apt install a package and remove it")

    def cosine(first: list[float], second: list[float]) -> float:
        return sum(one * two for one, two in zip(first, second))

    assert cosine(query, neighbour) > cosine(query, stranger)
