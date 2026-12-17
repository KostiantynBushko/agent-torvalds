"""The operator's one command: six files, three questions, nothing left behind.

``selftest`` is the smoke test a CI job with no model can run, so it is held to
the whole of the contract at once: offline, under two seconds, correct on
questions whose answers are known, and clean — the temporary corpus it writes is
gone when it returns, whichever way it returns.
"""

from __future__ import annotations

import socket
import tempfile
import time
from pathlib import Path

import pytest

from RAG import selftest


def _leftovers() -> set[Path]:
    """Return every directory the selftest of any run has left in the temp directory."""
    return {one for one in Path(tempfile.gettempdir()).glob("RAG-selftest-*")}


def test_the_selftest_passes_offline(capsys: pytest.CaptureFixture[str]) -> None:
    """The command of section 7.9, on the corpus it writes itself."""
    assert selftest() is True

    printed = capsys.readouterr().out
    assert "RAG selftest" in printed
    assert "hash-256 (offline, deterministic)" in printed
    assert "3 queries, 3/3 found in the top 3" in printed
    assert "cleanup     removed" in printed
    assert "OK" in printed


def test_the_selftest_needs_no_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole path — corpus, chunker, store, search — with the network taken away."""
    before = _leftovers()

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the selftest reached for a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)

    assert selftest() is True
    assert _leftovers() == before


def test_the_selftest_leaves_no_file_behind() -> None:
    """A command that wrote a corpus into the project would index it next time."""
    before = _leftovers()

    selftest()

    assert _leftovers() == before


def test_the_verbose_selftest_prints_the_hits(capsys: pytest.CaptureFixture[str]) -> None:
    """``--verbose`` is how an operator sees which file came back, and with what score."""
    assert selftest(verbose=True) is True

    printed = capsys.readouterr().out
    assert "retry.md" in printed
    assert "window.md" in printed
    assert "beta.py" in printed


def test_the_selftest_is_fast_enough_for_a_smoke_test() -> None:
    """Under two seconds, which is the acceptance of phase B, measured rather than hoped."""
    started = time.perf_counter()
    assert selftest() is True
    elapsed = time.perf_counter() - started

    assert elapsed < 2.0, f"the selftest took {elapsed:.2f}s"
