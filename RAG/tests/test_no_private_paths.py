"""Section 10 — the index is an artifact, and an artifact is a file that gets committed.

The module copies the project into a store and hands fragments of it to a
model, so it checks its own output the way ``tests/test_no_user_paths.py``
checks the repository: a path of the machine in the index is a path of the
machine in the next issue.
"""

from __future__ import annotations

import json
from pathlib import Path

from RAG import Manifest, ProjectIndex, Settings, chunk_file, scan_corpus


def _write_index(settings: Settings) -> Path:
    """Build the manifest of the fixture corpus where the settings put it, and return it."""
    scan = scan_corpus(settings)
    chunks = {one.path: chunk_file(one.path, one.text, settings) for one in scan.files}
    plan = Manifest.empty(
        embedder=settings.embedder_name,
        chunk_chars=settings.chunk_chars,
        overlap_chars=settings.overlap_chars,
    ).plan(
        scan,
        chunks,
        embedder=settings.embedder_name,
        chunk_chars=settings.chunk_chars,
        overlap_chars=settings.overlap_chars,
    )
    target = settings.index_path / "manifest.json"
    plan.next_manifest.save(target)
    return target


def test_the_index_stays_inside_the_project(settings: Settings, corpus_root: Path) -> None:
    """The only directory the module writes to is ``Settings.index_dir``, inside the root."""
    assert _write_index(settings).is_relative_to(corpus_root)


def test_the_manifest_carries_no_absolute_path(settings: Settings, corpus_root: Path) -> None:
    """Every path it holds is relative to the root, in POSIX form."""
    payload = json.loads(_write_index(settings).read_text(encoding="utf-8"))

    assert payload["files"]
    for rel in payload["files"]:
        assert not rel.startswith("/")
        assert ".." not in rel.split("/")
        assert str(corpus_root) not in rel


def test_the_manifest_carries_no_path_of_the_machine(
    settings: Settings, corpus_root: Path, tmp_path: Path
) -> None:
    """The shape of a home, and the directory the tests run in, are both absent."""
    text = _write_index(settings).read_text(encoding="utf-8")

    for forbidden in (str(tmp_path), str(corpus_root), str(Path.home()), "/home/", "C:\\Users"):
        assert forbidden not in text


def test_the_manifest_carries_hashes_and_not_timestamps(settings: Settings) -> None:
    """A store that records the account, the owner or the clock publishes them."""
    payload = json.loads(_write_index(settings).read_text(encoding="utf-8"))

    entry = payload["files"]["alpha.py"]
    assert set(entry) == {"content_hash", "chunks"}
    assert set(entry["chunks"][0]) == {"hash", "start_line", "end_line"}
    assert len(entry["content_hash"]) == 64


def test_no_file_of_a_built_index_carries_a_path_of_the_machine(
    settings: Settings, corpus_root: Path, tmp_path: Path
) -> None:
    """The store is the new surface of phase B, and it is checked the same way.

    ``vectors.npy`` is a binary file, so it is read as bytes: a float32 matrix has
    no paths in it, and the test says so for every file of the directory rather
    than for the ones that happen to be text.
    """
    ProjectIndex(settings=settings).build()

    files = sorted(one for one in settings.index_path.iterdir() if one.is_file())
    assert {one.name for one in files} == {
        "meta.json",
        "manifest.json",
        "chunks.jsonl",
        "vectors.npy",
    }

    for one in files:
        text = one.read_bytes().decode("utf-8", errors="ignore")
        for forbidden in (
            str(tmp_path),
            str(corpus_root),
            str(Path.home()),
            "/home/",
            "C:\\Users",
        ):
            assert forbidden not in text, f"{one.name} carries {forbidden!r}"


def test_the_index_directory_is_the_only_one_written(
    settings: Settings, corpus_root: Path
) -> None:
    """Rule R5 from the other side: nothing appears beside the index."""
    ProjectIndex(settings=settings).build()

    beside = sorted(one.name for one in (corpus_root / ".torvalds" / "project").iterdir())
    assert beside == ["index"]
