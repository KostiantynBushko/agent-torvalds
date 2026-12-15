"""The manifest: what changed, what was reused, and what cannot be reused.

The rules of section 7.5, each as a test: a ``touch`` embeds nothing, one
changed line embeds one chunk, a changed chunk size is incompatible and not
stale, a deleted file leaves the store, and an index built with another
embedder is refused instead of returning neighbours from another space.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from RAG import (
    EmbedderMismatch,
    IndexCorrupt,
    IndexIncompatible,
    Manifest,
    Settings,
    chunk_file,
    scan_corpus,
)
from RAG import manifest as manifest_module

from . import fixtures


def _plan(root_settings: Settings, previous: Manifest | None = None):
    """Scan the corpus, chunk it, and plan a build against *previous*."""
    scan = scan_corpus(root_settings)
    chunks = {one.path: chunk_file(one.path, one.text, root_settings) for one in scan.files}
    baseline = previous or Manifest.empty(
        embedder=root_settings.embedder_name,
        chunk_chars=root_settings.chunk_chars,
        overlap_chars=root_settings.overlap_chars,
    )
    return baseline.plan(
        scan,
        chunks,
        embedder=root_settings.embedder_name,
        chunk_chars=root_settings.chunk_chars,
        overlap_chars=root_settings.overlap_chars,
    )


def test_the_manifest_round_trips_through_a_file(tmp_path: Path, settings: Settings) -> None:
    """What is written is what is read, count for count and hash for hash."""
    plan = _plan(settings)
    target = tmp_path / "index" / "manifest.json"

    plan.next_manifest.save(target)
    loaded = Manifest.load(target)

    assert loaded == plan.next_manifest
    assert loaded.chunk_count == fixtures.EXPECTED.chunks
    assert loaded.file_count == fixtures.EXPECTED.files
    assert loaded.embedder == "hash-256"


def test_the_first_build_embeds_every_chunk(settings: Settings) -> None:
    """Nothing is in the index, so nothing can be reused."""
    plan = _plan(settings)

    assert list(plan.added) == sorted(fixtures.EXPECTED.chunk_counts)
    assert plan.changed == ()
    assert plan.removed == ()
    assert plan.embedded == len(set(plan.embedded_hashes))
    assert plan.embedded + plan.reused == plan.chunks
    assert not plan.is_noop


def test_the_second_build_embeds_nothing(settings: Settings) -> None:
    """An index that matches the project is a build that writes nothing."""
    first = _plan(settings)
    second = _plan(settings, first.next_manifest)

    assert second.embedded == 0
    assert second.reused == fixtures.EXPECTED.chunks
    assert second.unchanged == first.added
    assert second.is_noop


def test_a_file_touched_and_not_changed_embeds_nothing(
    corpus_root: Path, settings: Settings
) -> None:
    """A checkout rewrites every timestamp and changes no content."""
    first = _plan(settings)
    for one in sorted(corpus_root.rglob("*")):
        if one.is_file():
            one.touch()

    second = _plan(settings, first.next_manifest)

    assert second.embedded == 0
    assert second.is_noop


def test_one_changed_line_embeds_the_chunks_of_that_file(corpus_root: Path, settings: Settings) -> None:
    """A changed file is a changed file, and the rest of the index is not paid again."""
    fixtures.write_tree(
        corpus_root,
        {
            "first.txt": "".join(f"{number:03d} " * 10 + "\n" for number in range(20)),
            "second.txt": "".join(f"{number:03d} " * 10 + "\n" for number in range(20)),
        },
    )
    first = _plan(settings)

    (corpus_root / "first.txt").write_text(
        "".join(f"{number:03d} " * 10 + "\n" for number in range(19)) + "999 " * 10 + "\n",
        encoding="utf-8",
        newline="",
    )
    second = _plan(settings, first.next_manifest)

    assert second.changed == ("first.txt",)
    assert second.removed == ()
    assert 1 <= second.embedded <= 2, "the chunks of the changed file, and none of the others"
    assert second.reused >= 1, "the chunks of the file that did not change are reused"
    assert second.embedded + second.reused == second.chunks


def test_a_deleted_file_is_gone_from_the_next_manifest(
    corpus_root: Path, settings: Settings
) -> None:
    """A file that is no longer part of the project is no longer part of the index."""
    first = _plan(settings)
    (corpus_root / "notes.md").unlink()

    second = _plan(settings, first.next_manifest)

    assert second.removed == ("notes.md",)
    assert "notes.md" not in second.next_manifest.files
    assert second.embedded == 0


def test_a_deleted_file_is_not_reused_by_its_neighbour(
    corpus_root: Path, settings: Settings
) -> None:
    """The identities of a removed file stay in the old manifest, and nowhere else."""
    first = _plan(settings)
    removed = {chunk.hash for chunk in first.next_manifest.files["long.txt"].chunks}
    (corpus_root / "long.txt").unlink()

    second = _plan(settings, first.next_manifest)

    assert removed.isdisjoint(second.next_manifest.chunk_hashes)


def test_a_new_file_is_added_and_its_chunks_are_paid_for(
    corpus_root: Path, settings: Settings
) -> None:
    """An added file costs exactly its own chunks."""
    first = _plan(settings)
    fixtures.write_tree(corpus_root, {"added.txt": "a new paragraph of the project\n"})
    second = _plan(settings, first.next_manifest)

    assert second.added == ("added.txt",)
    assert second.embedded >= 1
    assert second.is_noop is False


def test_a_change_of_chunk_size_is_incompatible_and_not_stale(settings: Settings) -> None:
    """Chunks of a different size are not the same units, and reusing them is not reuse."""
    first = _plan(settings)
    wider = replace(settings, chunk_chars=2000, overlap_chars=200)

    with pytest.raises(IndexIncompatible, match="chunk_chars"):
        _plan(wider, first.next_manifest)


def test_a_change_of_overlap_is_incompatible(settings: Settings) -> None:
    """The overlap moves the boundaries, so it makes different chunks as well."""
    first = _plan(settings)
    other = replace(settings, overlap_chars=50)

    with pytest.raises(IndexIncompatible, match="overlap_chars"):
        _plan(other, first.next_manifest)


def test_a_change_of_the_format_version_is_incompatible(settings: Settings) -> None:
    """A layout that changed meaning is refused rather than misread."""
    first = _plan(settings)
    older = replace(first.next_manifest, format_version=0)

    with pytest.raises(IndexIncompatible, match="format"):
        _plan(settings, older)


def test_a_change_of_embedder_is_a_refusal_and_not_a_re_embed(settings: Settings) -> None:
    """Vectors of two spaces are silently comparable and confidently wrong."""
    first = _plan(settings)
    other = replace(settings, embedder="ollama", embed_model="nomic-embed-text")

    with pytest.raises(EmbedderMismatch) as raised:
        _plan(other, first.next_manifest)

    assert raised.value.expected == "hash-256"
    assert raised.value.actual == "ollama:nomic-embed-text"


@pytest.mark.parametrize("content", ["not json at all", "{}", '{"files": []}', '[1, 2, 3]'])
def test_a_manifest_that_is_not_a_manifest_is_corrupt(tmp_path: Path, content: str) -> None:
    """A file of the index that cannot be read is named, and the hint is the rebuild."""
    target = tmp_path / "manifest.json"
    target.write_text(content, encoding="utf-8")

    with pytest.raises(IndexCorrupt):
        Manifest.load(target)


def test_a_manifest_that_is_not_there_is_corrupt(tmp_path: Path) -> None:
    """The caller checks the file first; a missing one is still reported as corrupt."""
    with pytest.raises(IndexCorrupt, match="manifest.json"):
        Manifest.load(tmp_path / "manifest.json")


def test_a_manifest_with_a_missing_field_is_corrupt(tmp_path: Path) -> None:
    """A half-written file is refused, and the message says which field is gone."""
    target = tmp_path / "manifest.json"
    payload = {
        "format_version": 1,
        "chunk_chars": 1000,
        "overlap_chars": 100,
        "files": {"a.py": {"content_hash": "abc", "chunks": [{"hash": "def"}]}},
    }
    target.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(IndexCorrupt, match="missing"):
        Manifest.load(target)


def test_the_file_is_written_atomically(tmp_path: Path, settings: Settings) -> None:
    """A build interrupted leaves the previous manifest intact."""
    plan = _plan(settings)
    target = tmp_path / "manifest.json"
    plan.next_manifest.save(target)
    before = target.read_text(encoding="utf-8")

    def boom(*args: object, **kwargs: object) -> None:
        raise OSError("the disk is full")

    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(manifest_module.os, "replace", boom)
        with pytest.raises(OSError):
            plan.next_manifest.save(target)

    assert target.read_text(encoding="utf-8") == before
    assert not (tmp_path / "manifest.json.partial").exists()


def test_the_file_is_the_same_bytes_on_two_runs(tmp_path: Path, settings: Settings) -> None:
    """A generated artifact is a file that gets committed, so it is written the same way."""
    plan = _plan(settings)
    one = tmp_path / "one" / "manifest.json"
    other = tmp_path / "other" / "manifest.json"

    plan.next_manifest.save(one)
    _plan(settings).next_manifest.save(other)

    assert one.read_bytes() == other.read_bytes()
