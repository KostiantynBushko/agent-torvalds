"""Rule R2 — no test touches the network, and no code path of the corpus needs it.

The offline half of the module is the corpus, the chunker and the manifest, and
none of them has a reason to open a socket.  The test replaces ``socket.socket``
with a raiser and does the whole of the work, so that a single call that reaches
for a connection fails with the traceback of the caller instead of a timeout.

Phase B adds the store and the three verbs, and the rule covers them: a full
build and a full search run with ``socket.socket`` replaced by a raiser.  The
embedder of phase C is held to the same rule from the other side — it is never
constructed offline, and its client is imported inside the method that uses it,
because a constructor that connects is a constructor that cannot be tested.
"""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from RAG import Manifest, ProjectIndex, Settings, chunk_file, scan_corpus

from . import fixtures


@pytest.fixture
def no_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every attempt to open a socket fail inside the test that asks for it."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the offline path reached for a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def test_a_full_scan_and_plan_never_reaches_for_a_socket(
    no_socket: None, settings: Settings, tmp_path: Path
) -> None:
    """The corpus, the chunks and the manifest are made with the network blocked."""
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

    target = tmp_path / "index" / "manifest.json"
    plan.next_manifest.save(target)

    assert scan.file_count == fixtures.EXPECTED.files
    assert plan.chunks == fixtures.EXPECTED.chunks
    assert Manifest.load(target).chunk_count == fixtures.EXPECTED.chunks


def test_the_command_line_build_dry_run_needs_no_network(no_socket: None, corpus_root: Path) -> None:
    """``build --dry-run`` is offline as well — it is the command CI will run."""
    from RAG.cli import main

    assert main(["build", "--dry-run", "--root", str(corpus_root)]) == 0


def test_a_full_build_and_search_never_reaches_for_a_socket(
    no_socket: None, settings: Settings
) -> None:
    """Every verb of phase B, with the network taken away: build, search, status."""
    index = ProjectIndex(settings=settings)

    report = index.build()
    hits = index.search("double value", k=3)
    state = index.status()

    assert report.chunks == fixtures.EXPECTED.chunks
    assert hits[0].path == "sub/inner.py"
    assert state.is_fresh
