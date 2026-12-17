"""The corpus: what is in it, and why the rest is not.

Every reason of section 7.2 is exercised here, and each one is asserted by its
count and by the paths it names: a skip that is counted but not visible is a
skip the operator cannot check.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from RAG import CorpusError, Settings, Skip, scan_corpus

from . import fixtures

#: The files of the fixture corpus, in the order the scan returns them.
EXPECTED_PATHS = [
    "alpha.py",
    "boundary.txt",
    "empty.txt",
    "long.txt",
    "notes.md",
    "sub/inner.py",
    "unicode.txt",
]


def _reasons(scan: object, reason: str) -> list[str]:
    """Return the paths skipped for one reason, in order."""
    return [entry.path for entry in scan.skipped if entry.reason == reason]  # type: ignore[attr-defined]


def test_the_corpus_is_the_files_and_the_characters_of_the_fixture(settings: Settings) -> None:
    """The count of every file, of the characters and of the estimated tokens."""
    scan = scan_corpus(settings)

    assert [one.path for one in scan.files] == EXPECTED_PATHS
    assert scan.file_count == fixtures.EXPECTED.files
    assert scan.chars == fixtures.EXPECTED.chars
    assert scan.tokens == fixtures.EXPECTED.tokens
    assert scan.size_bytes == sum(one.size_bytes for one in scan.files)


def test_every_reason_is_counted_the_way_the_policy_says(settings: Settings) -> None:
    """The table of the skips is the policy, with a count for each of its rules."""
    scan = scan_corpus(settings)

    assert scan.skipped_counts == fixtures.EXPECTED_SKIPS
    assert _reasons(scan, Skip.EXCLUDED) == ["investigate/notes.md", "tests/test_sample.py"]
    assert _reasons(scan, Skip.DENIED) == [".env", "secret.pem"]
    assert _reasons(scan, Skip.BINARY) == ["binary.bin"]
    assert _reasons(scan, Skip.UNREADABLE) == ["broken.txt"]
    assert _reasons(scan, Skip.IGNORED_DIR) == ["node_modules"]


def test_a_reason_that_did_not_happen_is_still_printed_with_a_zero(settings: Settings) -> None:
    """The operator reads the whole policy, not the part of it that fired."""
    counts = scan_corpus(settings).skipped_counts

    assert set(counts) == set(Skip.ORDER)
    assert counts[Skip.TOO_LARGE] == 0
    assert counts[Skip.OUTSIDE_ROOT] == 0


def test_the_text_of_a_file_is_the_text_of_the_file(corpus_root: Path, settings: Settings) -> None:
    """The scan returns content, not only a size: the build has one read per file."""
    by_path = {one.path: one for one in scan_corpus(settings).files}

    assert by_path["alpha.py"].text == "0123456789\n" * 30
    assert by_path["alpha.py"].chars == 330
    assert by_path["unicode.txt"].text == "héllo wörld — ünïcode\n"
    assert by_path["unicode.txt"].chars == 22
    assert by_path["empty.txt"].text == ""


def test_a_path_is_relative_in_posix_form(corpus_root: Path, settings: Settings) -> None:
    """An absolute path of the machine never enters a chunk, a manifest or a prompt."""
    for one in scan_corpus(settings).files:
        assert not one.path.startswith("/")
        assert "\\" not in one.path
        assert str(corpus_root) not in one.path


def test_the_content_hash_is_the_bytes_and_not_the_clock(
    corpus_root: Path, settings: Settings
) -> None:
    """The same bytes in two places hash the same; a changed byte hashes differently."""
    before = {one.path: one.content_hash for one in scan_corpus(settings).files}

    (corpus_root / "copy.txt").write_text("0123456789\n" * 30, encoding="utf-8", newline="")
    after = {one.path: one.content_hash for one in scan_corpus(settings).files}

    assert after["copy.txt"] == before["alpha.py"]
    assert len(before["alpha.py"]) == 64

    (corpus_root / "alpha.py").write_text("0123456789\n" * 29, encoding="utf-8", newline="")
    changed = {one.path: one.content_hash for one in scan_corpus(settings).files}
    assert changed["alpha.py"] != before["alpha.py"]


def test_a_file_touched_and_not_changed_keeps_its_hash(
    corpus_root: Path, settings: Settings
) -> None:
    """``touch`` changes the timestamp of nothing that matters."""
    before = {one.path: one.content_hash for one in scan_corpus(settings).files}
    (corpus_root / "notes.md").touch()
    after = {one.path: one.content_hash for one in scan_corpus(settings).files}

    assert after == before


def test_the_scan_is_deterministic(settings: Settings) -> None:
    """Two runs over one tree produce one corpus."""
    assert scan_corpus(settings) == scan_corpus(settings)


def test_a_file_over_the_limit_is_counted_and_not_read(settings: Settings) -> None:
    """``too_large`` is a reason, and the file it names is the file to exclude."""
    scan = scan_corpus(replace(settings, max_file_bytes=10))

    assert [one.path for one in scan.files] == ["empty.txt"]
    assert scan.skipped_counts[Skip.TOO_LARGE] == 7


def test_a_symlink_that_leaves_the_project_is_not_followed(
    corpus_root: Path, tmp_path: Path, settings: Settings
) -> None:
    """The one way a private path of the machine reaches an index (section 10)."""
    outside = tmp_path / "outside.txt"
    outside.write_text("not part of the project\n", encoding="utf-8")
    link = corpus_root / "linked.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("this system does not create symlinks")

    scan = scan_corpus(settings)

    assert "linked.txt" not in {one.path for one in scan.files}
    assert _reasons(scan, Skip.OUTSIDE_ROOT) == ["linked.txt"]
    assert scan.skipped_counts[Skip.OUTSIDE_ROOT] == 1


def test_a_symlink_inside_the_project_is_followed(corpus_root: Path, settings: Settings) -> None:
    """A link that stays inside the project points at knowledge like any other path."""
    link = corpus_root / "linked.py"
    try:
        link.symlink_to(corpus_root / "alpha.py")
    except (OSError, NotImplementedError):
        pytest.skip("this system does not create symlinks")

    by_path = {one.path: one for one in scan_corpus(settings).files}

    assert by_path["linked.py"].content_hash == by_path["alpha.py"].content_hash


def test_a_symlinked_directory_is_pruned_and_counted(
    corpus_root: Path, settings: Settings
) -> None:
    """A walk that follows directory links can loop, so it follows none of them."""
    link = corpus_root / "linked_dir"
    try:
        link.symlink_to(corpus_root / "sub")
    except (OSError, NotImplementedError):
        pytest.skip("this system does not create symlinks")

    scan = scan_corpus(settings)

    assert _reasons(scan, Skip.SYMLINK_DIR) == ["linked_dir"]
    assert scan.skipped_counts[Skip.SYMLINK_DIR] == 1


def test_a_root_that_is_not_a_directory_is_a_corpus_error(tmp_path: Path) -> None:
    """There is no corpus at all — which is raised, and not counted."""
    (tmp_path / "a_file.txt").write_text("x", encoding="utf-8")
    with pytest.raises(CorpusError):
        scan_corpus(Settings(root=tmp_path / "a_file.txt"))


def test_a_root_that_does_not_exist_is_a_corpus_error(tmp_path: Path) -> None:
    """The message names the root the caller said, and the hint says what to pass."""
    with pytest.raises(CorpusError):
        scan_corpus(Settings(root=tmp_path / "nowhere"))


def test_a_corpus_that_is_empty_is_a_corpus_error(tmp_path: Path) -> None:
    """A project whose every path is denied is a mistake, not an empty index."""
    root = tmp_path / "project"
    root.mkdir()
    (root / ".env").write_text("TOKEN=1\n", encoding="utf-8")

    with pytest.raises(CorpusError, match="empty"):
        scan_corpus(Settings(root=root))


def test_a_git_root_indexes_what_git_tracks_and_nothing_else(tmp_path: Path) -> None:
    """An operator's scratch file is not knowledge, and a walk would index it."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")

    root = tmp_path / "repository"
    root.mkdir()
    fixtures.write_tree(
        root,
        {
            "tracked.py": "print('tracked')\n",
            ".env": "TOKEN=1\n",
            "tests/test_ignored_by_the_policy.py": "def test_nothing():\n    pass\n",
        },
    )
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    (root / "scratch.txt").write_text("a thought\n", encoding="utf-8")

    scan = scan_corpus(Settings(root=root, exclude=("tests/",)))

    assert [one.path for one in scan.files] == ["tracked.py"]
    assert "scratch.txt" not in {one.path for one in scan.skipped}
    assert _reasons(scan, Skip.DENIED) == [".env"]
    assert _reasons(scan, Skip.EXCLUDED) == ["tests/test_ignored_by_the_policy.py"]


def test_the_index_directory_is_never_part_of_the_corpus(tmp_path: Path) -> None:
    """A store that indexed itself would never be fresh again.

    The default directory sits under ``.torvalds/.rag/``, whose ``.rag/``
    the deny-list refuses wherever it appears.  This is about **any**
    directory the operator names: a
    build writes ``meta.json``, ``manifest.json``, ``chunks.jsonl`` and
    ``vectors.npy`` into it, those files change with every build, and a corpus
    that held them would find its own store changed the moment it wrote it.
    """
    root = tmp_path / "project"
    fixtures.write_tree(root, {"alpha.py": "print('alpha')\n", "index/keep.py": "print('kept')\n"})
    (root / "store").mkdir()
    (root / "store" / "meta.json").write_text("{}\n", encoding="utf-8")
    (root / "store" / "chunks.jsonl").write_text("{}\n", encoding="utf-8")

    scan = scan_corpus(Settings(root=root, index_dir="store"))

    assert [one.path for one in scan.files] == ["alpha.py", "index/keep.py"]
    assert _reasons(scan, Skip.IGNORED_DIR) == ["store"]
    assert "the index of the project" in scan.skipped[0].detail


def test_a_tracked_index_directory_is_skipped_as_well(tmp_path: Path) -> None:
    """A repository lists the files git tracks - which may include the store."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")

    root = tmp_path / "repository"
    root.mkdir()
    fixtures.write_tree(root, {"tracked.py": "print('tracked')\n", "store/meta.json": "{}\n"})
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)

    scan = scan_corpus(Settings(root=root, index_dir="store"))

    assert [one.path for one in scan.files] == ["tracked.py"]
    assert _reasons(scan, Skip.IGNORED_DIR) == ["store/meta.json"]
