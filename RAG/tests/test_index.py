"""The three verbs, end to end, on the fixture corpus.

Most of what can go wrong with a retrieval module goes wrong before a model is
involved: the wrong files are indexed, the chunks are the wrong size, the store
disagrees with the manifest, the embedder of the query is not the embedder of the
index.  Every one of those is a case here, and each of them raises rather than
returning a list that looks like an answer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import pytest

from RAG import (
    EmbedderMismatch,
    IndexCorrupt,
    IndexIncompatible,
    IndexMissing,
    IndexStale,
    ProjectIndex,
    Settings,
    open_index,
)
from RAG.store import NumpyStore, StoreFormat

from . import fixtures


class OtherEmbedder:
    """An embedder of the same size and another name: the mismatch of section 9.2."""

    name = "other-256"
    dimensions = 256

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return the zero vector for every text, which is all this test needs."""
        return [[0.0] * self.dimensions for _ in texts]


def _build(settings: Settings) -> ProjectIndex:
    """Build the index of the fixture corpus and return it open."""
    index = ProjectIndex(settings=settings)
    index.build()
    return index


def test_a_build_reports_the_numbers_of_the_corpus(settings: Settings) -> None:
    """The report is the same arithmetic the tests of phase A check by hand."""
    report = ProjectIndex(settings=settings).build()

    assert report.files == fixtures.EXPECTED.files
    assert report.chunks == fixtures.EXPECTED.chunks
    assert report.embedded == fixtures.EXPECTED.chunks
    assert report.reused == 0
    assert report.corpus_chars == fixtures.EXPECTED.chars
    assert report.corpus_tokens == fixtures.EXPECTED.tokens
    assert report.skipped == fixtures.EXPECTED_SKIPS
    assert report.embedder == "hash-256"
    assert not report.dry_run


def test_a_dry_run_reports_the_same_numbers_and_writes_nothing(
    settings: Settings, corpus_root: Path
) -> None:
    """The command an operator runs before agreeing to spend the embedding calls."""
    report = ProjectIndex(settings=settings).build(dry_run=True)

    assert report.chunks == fixtures.EXPECTED.chunks
    assert report.dry_run
    assert not (corpus_root / ".torvalds").exists()


def test_a_search_finds_the_file_that_holds_the_words(settings: Settings) -> None:
    """The property the fixture embedder can prove: a rare identifier finds its file."""
    index = _build(settings)

    hits = index.search("double value", k=3)

    assert hits[0].path == "sub/inner.py"
    assert hits[0].start_line == 1
    assert hits[0].score is not None and hits[0].score > 0
    assert "def double(value)" in hits[0].text


def test_the_default_number_of_hits_is_the_setting(corpus_root: Path) -> None:
    """``top_k`` is a setting and not a constant of the search."""
    settings = Settings(root=corpus_root, embedder="hash", top_k=2)
    index = _build(settings)

    assert len(index.search("double value")) == 2


def test_status_of_a_fresh_index_is_fresh(settings: Settings) -> None:
    """The three verbs read one truth, and this is what it says when they agree."""
    _build(settings)

    state = ProjectIndex(settings=settings).status()

    assert state.exists
    assert state.is_fresh
    assert state.files == fixtures.EXPECTED.files
    assert state.chunks == fixtures.EXPECTED.chunks
    assert state.embedder == "hash-256"
    assert state.chunk_chars == 1000
    assert state.overlap_chars == 100
    assert state.stale_files == ()
    assert state.incompatible is None
    assert state.built_at is not None
    assert state.index_dir == ".torvalds/project/index"


def test_status_of_a_project_with_no_index_says_so(settings: Settings) -> None:
    """No index is a state and not a failure: the fields are empty, not invented."""
    state = ProjectIndex(settings=settings).status()

    assert not state.exists
    assert not state.is_fresh
    assert state.chunks == 0
    assert state.embedder is None


def test_a_search_without_an_index_names_the_command_that_builds_one(settings: Settings) -> None:
    """``[]`` from a working index and ``[]`` from a broken one are different facts."""
    with pytest.raises(IndexMissing) as raised:
        ProjectIndex(settings=settings).search("double value")

    assert raised.value.hint == "python -m RAG build"
    assert ".torvalds/project/index" in raised.value.message


def test_an_empty_question_is_refused(settings: Settings) -> None:
    """A question of no characters resembles everything equally, which is nothing."""
    _build(settings)

    with pytest.raises(ValueError):
        ProjectIndex(settings=settings).search("   ")
    with pytest.raises(ValueError):
        ProjectIndex(settings=settings).search("anything", k=0)


def test_a_changed_file_makes_the_index_stale_and_names_it(settings: Settings) -> None:
    """The files are carried, not only counted: they are the operator's decision."""
    _build(settings)
    fixtures.write_tree(settings.root, {"another.py": "print('another')\n"})

    state = ProjectIndex(settings=settings).status()
    assert state.stale_files == ("another.py",)
    assert not state.is_fresh

    with pytest.raises(IndexStale) as raised:
        ProjectIndex(settings=settings).search("double value")
    assert raised.value.files == ("another.py",)


def test_a_stale_index_still_answers_when_the_caller_says_it_may(settings: Settings) -> None:
    """The caller that knows better says so; the module does not decide for it."""
    _build(settings)
    fixtures.write_tree(settings.root, {"another.py": "print('another')\n"})

    hits = ProjectIndex(settings=settings).search("double value", k=1, strict=False)

    assert hits[0].path == "sub/inner.py"


def test_another_embedder_is_a_refusal_and_not_a_search(settings: Settings) -> None:
    """Vectors of two spaces are silently comparable and confidently wrong."""
    _build(settings)
    index = ProjectIndex(settings=settings, embedder=OtherEmbedder())

    with pytest.raises(EmbedderMismatch) as raised:
        index.search("double value")
    assert raised.value.expected == "hash-256"
    assert raised.value.actual == "other-256"

    with pytest.raises(EmbedderMismatch):
        open_index(settings=settings, embedder=OtherEmbedder())


def test_open_index_adopts_the_embedder_of_the_index(settings: Settings) -> None:
    """A caller that does not know which embedder built the index does not guess."""
    _build(settings)

    index = open_index(settings=settings)

    assert index.embedder.name == "hash-256"


def test_open_index_without_an_index_is_missing(settings: Settings) -> None:
    """The convenience function raises the same error as the class."""
    with pytest.raises(IndexMissing):
        open_index(settings=settings)


def test_another_chunk_size_is_incompatible(settings: Settings) -> None:
    """Chunks of another size are not the same units, and reuse across them is not reuse."""
    _build(settings)
    index = ProjectIndex(settings=Settings(root=settings.root, embedder="hash", chunk_chars=500))

    state = index.status()
    assert state.incompatible is not None
    assert "chunk_chars" in state.incompatible

    with pytest.raises(IndexIncompatible):
        index.search("double value")


def test_a_truncated_matrix_is_a_corrupt_index(settings: Settings) -> None:
    """A file of the index that is half of itself is refused, not searched."""
    _build(settings)
    vectors = settings.index_path / StoreFormat.VECTORS
    raw = vectors.read_bytes()
    vectors.write_bytes(raw[: len(raw) // 2])

    with pytest.raises(IndexCorrupt) as raised:
        ProjectIndex(settings=settings).search("double value")
    assert raised.value.path == StoreFormat.VECTORS


def test_a_build_writes_inside_the_index_directory_and_nowhere_else(
    settings: Settings, corpus_root: Path
) -> None:
    """Rule R5 — the file system is a parameter, and the index is the only place written."""
    before = {one.relative_to(corpus_root) for one in corpus_root.rglob("*")}

    ProjectIndex(settings=settings).build()

    after = {one.relative_to(corpus_root) for one in corpus_root.rglob("*")}
    written = after - before
    index_dir = Path(settings.index_dir)
    assert written
    # The index directory and the parents it has to create to exist; nothing else.
    assert all(
        one.is_relative_to(index_dir) or index_dir.is_relative_to(one) for one in written
    )
    assert not (corpus_root / ".torvalds" / "project" / "index.tmp").exists()
    assert not (corpus_root / ".torvalds" / "project" / "index.old").exists()


def test_a_build_that_dies_leaves_the_previous_index_intact(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A build interrupted mid-write must not leave the agent a half-written index."""
    _build(settings)

    def refuse(self: NumpyStore, directory: Path) -> None:
        raise OSError("the disk went away")

    monkeypatch.setattr(NumpyStore, "save", refuse)

    with pytest.raises(OSError):
        ProjectIndex(settings=settings).build()

    monkeypatch.undo()

    hits = ProjectIndex(settings=settings).search("double value", k=1)
    assert hits[0].path == "sub/inner.py"
    assert not (settings.index_path.with_name("index.tmp")).exists()
    assert not (settings.index_path.with_name("index.old")).exists()


def test_a_build_can_be_repeated_and_gives_the_same_numbers(settings: Settings) -> None:
    """Phase B rebuilds from the corpus; the second build is the first build."""
    first = ProjectIndex(settings=settings).build()
    second = ProjectIndex(settings=settings).build()

    assert (first.files, first.chunks, first.embedded) == (
        second.files,
        second.chunks,
        second.embedded,
    )
    assert ProjectIndex(settings=settings).search("double value", k=1)[0].path == "sub/inner.py"
