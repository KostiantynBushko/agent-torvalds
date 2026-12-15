"""The command of the module: what it prints, what it exits with, what it writes.

This is phase A, so two commands run and the others say they are phase B.  The
tests hold the three promises of the command line: the numbers of the plan, the
exit codes a script can branch on, and — rule R5 — that a dry run leaves the
tree exactly as it found it.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from RAG import Manifest, Settings, chunk_file, scan_corpus
from RAG.cli import main

from . import fixtures


@pytest.fixture
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear the variables of the module, and use the fixture embedder.

    The command reads the environment through ``Settings.from_env``, so a
    variable set in the shell of whoever runs the suite would otherwise change
    what the tests see.
    """
    for name in list(os.environ):
        if name.startswith("TORVALDS_RAG_") or name in {"OLLAMA_HOST", "TORVALDS_OLLAMA_HOST"}:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TORVALDS_RAG_EMBEDDER", "hash")


def _snapshot(root: Path) -> list[str]:
    """Return every path under *root*, so that a test can say nothing was written."""
    return sorted(str(one.relative_to(root)) for one in root.rglob("*"))


def _write_index(corpus_root: Path) -> Manifest:
    """Write the manifest of the fixture corpus the way a build of phase B would."""
    settings = Settings(root=corpus_root, embedder="hash")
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
    plan.next_manifest.save(settings.index_path / "manifest.json")
    return plan.next_manifest


def test_a_dry_run_reports_the_numbers_and_writes_nothing(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command the operator runs before agreeing to spend the embedding calls."""
    before = _snapshot(corpus_root)

    assert main(["build", "--dry-run", "--root", str(corpus_root)]) == 0

    printed = capsys.readouterr().out
    assert f"{fixtures.EXPECTED.files} files" in printed
    assert f"{fixtures.EXPECTED.chunks:,} at 1,000 characters" in printed
    assert f"~{fixtures.EXPECTED.tokens:,} tokens" in printed
    assert "dry run" in printed
    assert _snapshot(corpus_root) == before
    assert not (corpus_root / ".torvalds").exists()


def test_a_dry_run_names_every_reason_of_the_policy(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The table is the whole policy: the reasons that fired and the reasons that did not."""
    assert main(["build", "--dry-run", "--root", str(corpus_root)]) == 0

    printed = capsys.readouterr().out
    assert "excluded 2" in printed
    assert "denied 2" in printed
    assert "binary 1" in printed
    assert "unreadable 1" in printed
    assert "too_large 0" in printed


def test_the_verbose_switch_names_the_skipped_files(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A count says how much was left out; the operator also wants to know what."""
    assert main(["-v", "build", "--dry-run", "--root", str(corpus_root)]) == 0

    printed = capsys.readouterr().out
    assert "binary.bin" in printed
    assert "secret.pem" in printed
    assert "an environment file" in printed


def test_a_build_without_the_dry_run_refuses_and_says_why(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Phase A has no store, and a command that pretended otherwise would be a lie."""
    assert main(["build", "--root", str(corpus_root)]) == 2

    printed = capsys.readouterr().err
    assert "phase B" in printed
    assert "--dry-run" in printed


def test_a_status_without_an_index_names_the_command_that_makes_one(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit code 1 is "there is no index", which a script can branch on."""
    assert main(["status", "--root", str(corpus_root)]) == 1

    printed = capsys.readouterr().out
    assert "no index at .torvalds/project/index" in printed
    assert "python -m RAG build" in printed


def test_a_status_of_an_index_that_matches_the_project_is_a_success(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An index that needs no work is exit code 0, and the numbers of what it holds."""
    _write_index(corpus_root)

    assert main(["status", "--root", str(corpus_root)]) == 0

    printed = capsys.readouterr().out
    assert f"{fixtures.EXPECTED.files:,} files, {fixtures.EXPECTED.chunks:,} chunks" in printed
    assert "embedder     hash-256" in printed
    assert "0 added, 0 changed, 0 removed, 7 unchanged" in printed


def test_a_status_of_a_changed_project_is_not_a_success(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stale index is exit code 1, and the sentence names what changed."""
    _write_index(corpus_root)
    fixtures.write_tree(corpus_root, {"another.py": "print('another')\n"})

    assert main(["status", "--root", str(corpus_root)]) == 1

    printed = capsys.readouterr().out
    assert "1 added, 0 changed, 0 removed, 7 unchanged" in printed


def test_the_output_carries_no_path_of_the_machine(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The project is named, not pathed: the output is pasted into issues (rule 7)."""
    assert main(["-v", "build", "--dry-run", "--root", str(corpus_root)]) == 0

    printed = capsys.readouterr().out
    assert str(corpus_root) not in printed
    assert str(Path.home()) not in printed
    assert "/home/" not in printed


def test_a_command_that_does_not_exist_is_an_error_of_the_parser(
    environment: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Argparse owns the usage, and the exit code of a usage error is 2."""
    with pytest.raises(SystemExit) as raised:
        main(["nonsense"])

    assert raised.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_no_command_prints_the_usage(environment: None, capsys: pytest.CaptureFixture[str]) -> None:
    """A bare invocation is not a silent success."""
    assert main([]) == 2
    assert "build" in capsys.readouterr().out


def test_a_size_from_the_command_line_wins_over_the_default(
    environment: None, corpus_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The two sizes of the chunker are flags, because the cost is computed from them."""
    assert main(["build", "--dry-run", "--root", str(corpus_root), "--chunk-chars", "200"]) == 0

    printed = capsys.readouterr().out
    assert "at 200 characters with 100 of overlap" in printed


def test_a_corpus_that_cannot_be_read_is_one_line_and_exit_two(
    environment: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A typed failure is one line and a hint, and never a traceback."""
    missing = tmp_path / "nowhere"

    assert main(["build", "--dry-run", "--root", str(missing)]) == 2

    printed = capsys.readouterr().err
    assert "cannot be reached" in printed
    assert "Traceback" not in printed
