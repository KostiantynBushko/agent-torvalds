"""Which files are indexed, and why the others are not.

The question a RAG answers badly is "which of the several hundred files", and
the corpus is where that is decided — once, explicitly, and reported.  Every
skip is counted with its reason, because a corpus that silently leaves a file
out is a corpus whose answers cannot be explained (section 7.2 of
``docs/proposals/rag-module.md``).

**Selection.**  When the root is a git repository, ``git ls-files -z`` — the
tracked files only, because an operator's scratch file is not knowledge.
Otherwise a walk.  ``.gitignore`` is parsed in neither case: the deny-list and
the exclusions are the whole policy, because a policy that reads ``.gitignore``
is a policy that differs between a git root and a plain directory.

**The paths that are skipped, and why:**

``excluded``
    Matches one of ``Settings.exclude``, which is empty unless the caller sets
    it: what belongs to a corpus is the caller's decision, not this module's.
``ignored_dir``
    A generated directory (``.venv``, ``__pycache__``, ``node_modules``,
    ``.idea``, ``.pytest_cache``, ``.ruff_cache``).  A walk prunes it and
    counts the directory once; a git listing never carries its files.
``denied``
    A secret or the history: ``.env`` and ``.env.*``, ``*.pem``, ``*.key``,
    ``*.p12``, ``id_rsa*``, a name containing ``credential`` or ``secret``,
    anything under ``.git/`` or ``.rag/``.
``outside_root``
    A symlink whose target resolves outside the project.  A link that leaves
    the project is the one way a private path of the machine reaches an
    index (section 10).
``symlink_dir``
    A symlinked directory.  Not followed — a walk that follows them can
    loop — and counted rather than silently absent.
``not_a_file``
    A git submodule, a socket, a device, a directory that git lists as one
    path.
``too_large``
    Larger than ``Settings.max_file_bytes``.
``binary``
    A NUL byte in the first 8,192 bytes.
``unreadable``
    A permission error, or bytes that are not UTF-8.

**One read per file.**  The scan returns the text as well as the metadata, so
that a dry run and a build see the same bytes and no file is read twice.  A
corpus of this project is under 10 MB, and the alternative — decode the head
now and the whole file later — is the place where the two counts disagree.

**Everything is sorted.**  Two runs over one tree produce one list.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .errors import CorpusError
from .settings import Settings

class Estimate:
    """How the module estimates tokens, and why it is only an estimate.

    The rule is four characters per token: a ratio, not a tokenizer, and every
    table that prints a token count says so.  It is computed here rather than
    imported, so that the package depends on nothing outside itself (rule R1).
    """

    #: The number of characters the module counts as one token.
    CHARS_PER_TOKEN = 4

    @classmethod
    def tokens(cls, chars: int) -> int:
        """Return the estimated tokens of a number of characters."""
        return (chars + cls.CHARS_PER_TOKEN - 1) // cls.CHARS_PER_TOKEN


class Skip:
    """The reasons a path is not in the corpus, and their order in a report."""

    EXCLUDED = "excluded"
    IGNORED_DIR = "ignored_dir"
    DENIED = "denied"
    OUTSIDE_ROOT = "outside_root"
    SYMLINK_DIR = "symlink_dir"
    NOT_A_FILE = "not_a_file"
    TOO_LARGE = "too_large"
    BINARY = "binary"
    UNREADABLE = "unreadable"

    #: The reasons in the order a report prints them: the operator's own
    #: policy first, then the shape of the file, then the failure to read it.
    ORDER = (
        EXCLUDED,
        IGNORED_DIR,
        DENIED,
        OUTSIDE_ROOT,
        SYMLINK_DIR,
        NOT_A_FILE,
        TOO_LARGE,
        BINARY,
        UNREADABLE,
    )


class Deny:
    """The patterns that never enter an index, wherever they appear.

    A class and not module-level constants, because rule R3 forbids
    module-level state of any kind — and a deny-list that a caller can rebind
    between two builds is a deny-list that stopped being a rule.
    """

    #: The name of an environment file, or the prefix of one.
    ENV_NAME = ".env"

    #: Suffixes of private keys and certificates.
    SUFFIXES = (".pem", ".key", ".p12")

    #: Prefixes of the private keys of the machine.
    NAME_PREFIXES = ("id_rsa",)

    #: Words anywhere in a name that mark a file of credentials.
    WORDS = ("credential", "secret")

    #: Directories that never enter an index, and the prefixes of their paths.
    DIRECTORIES = (".git", ".rag")
    PATH_PREFIXES = (".git/", ".rag/")


class Ignored:
    """The generated directories that are never part of what a project knows."""

    NAMES = frozenset(
        {".venv", "__pycache__", "node_modules", ".idea", ".pytest_cache", ".ruff_cache"}
    )


@dataclass(frozen=True)
class CorpusFile:
    """One file of the corpus, read once.

    Attributes:
        path: The path **relative to the root**, in POSIX form.  An absolute
            path of the machine never enters a chunk, a manifest or a prompt.
        text: The decoded content.
        size_bytes: The size of the file on disk.
        content_hash: The sha256 of the raw bytes — what the manifest carries
            instead of an mtime or a mode.
    """

    path: str
    text: str
    size_bytes: int
    content_hash: str

    @property
    def chars(self) -> int:
        """Return the number of characters of the file."""
        return len(self.text)


@dataclass(frozen=True)
class SkippedFile:
    """One path that is not in the corpus, and the reason it is not.

    Attributes:
        path: The path relative to the root, in POSIX form.
        reason: One of :class:`Skip`.
        detail: One clause of why, for the operator reading the report.
    """

    path: str
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class CorpusScan:
    """The corpus of one project, and the table of what it left out.

    Attributes:
        files: The files that are indexed, sorted by path.
        skipped: The paths that are not, sorted by path.
    """

    files: tuple[CorpusFile, ...]
    skipped: tuple[SkippedFile, ...]

    @property
    def file_count(self) -> int:
        """Return the number of files in the corpus."""
        return len(self.files)

    @property
    def chars(self) -> int:
        """Return the number of characters of the corpus."""
        return sum(len(one.text) for one in self.files)

    @property
    def size_bytes(self) -> int:
        """Return the number of bytes of the corpus on disk."""
        return sum(one.size_bytes for one in self.files)

    @property
    def tokens(self) -> int:
        """Return the estimated tokens of the corpus.

        The estimate is a rule of thumb — four characters per token — and it
        is an estimate.  Every table that prints it says so.
        """
        return Estimate.tokens(self.chars)

    @property
    def skipped_counts(self) -> dict[str, int]:
        """Return every reason with its count, in the order a report prints them.

        The reasons that did not happen are listed with a zero, so that the
        table the operator reads is the whole policy and not the part of it
        that fired.
        """
        counts = dict.fromkeys(Skip.ORDER, 0)
        for entry in self.skipped:
            counts[entry.reason] = counts.get(entry.reason, 0) + 1
        return counts


def scan_corpus(settings: Settings) -> CorpusScan:
    """Read the corpus of the project the settings name.

    Args:
        settings: The settings, whose ``root`` is the project.

    Returns:
        The corpus, with the text of every file and the table of the skips.

    Raises:
        CorpusError: The root is not a directory, cannot be read, or no file
            of it survived the policy.
    """
    root = _root_of(settings)

    candidates, skipped = _candidates(root, settings)
    files: list[CorpusFile] = []

    for rel in candidates:
        outcome = _read(root, rel, settings)
        if isinstance(outcome, CorpusFile):
            files.append(outcome)
        else:
            skipped.append(outcome)

    if not files:
        raise CorpusError(
            f"the corpus of {root.name} is empty: every path was skipped",
            "check TORVALDS_RAG_EXCLUDE and the deny-list, or the root",
        )

    return CorpusScan(
        files=tuple(sorted(files, key=lambda one: one.path)),
        skipped=tuple(sorted(skipped, key=lambda one: one.path)),
    )


def _root_of(settings: Settings) -> Path:
    """Return the resolved root, or raise if it is not a readable directory.

    Args:
        settings: The settings that name the root.

    Returns:
        The absolute path of the root, with its symlinks resolved.

    Raises:
        CorpusError: The root is not a directory, or cannot be listed.
    """
    root = Path(settings.root).expanduser()
    try:
        resolved = root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise CorpusError(
            f"the root {root} cannot be reached: {exc.strerror or exc}",
            "pass a directory that exists: --root",
        ) from None
    if not resolved.is_dir():
        raise CorpusError(f"the root {root} is not a directory", "pass a directory: --root")
    try:
        with os.scandir(resolved) as entries:
            next(entries, None)
    except OSError as exc:
        raise CorpusError(
            f"the root {root} cannot be listed: {exc.strerror or exc}",
            "check the permissions of the project directory",
        ) from None
    return resolved


def _under_index(rel: str, settings: Settings) -> bool:
    """Whether *rel* is inside the directory the index itself is written to.

    The index is a file of the project and it is **not** knowledge of the
    project.  A build that indexed its own store would embed the vectors of
    yesterday's answer, and would never be fresh again: its own files change
    under it with every build, so the build after a build would always find
    something to do, and what it embedded would be the index of the index.

    The default directory sits under ``.torvalds/.rag/``, and its ``.rag/``
    part is denied wherever an operator names it.  This holds for **any**
    directory the operator names, which is why it is computed from the
    settings and not added to the deny-list.

    Args:
        rel: The path relative to the root, in POSIX form.
        settings: The settings, which name the directory of the index.

    Returns:
        Whether the path belongs to the store.
    """
    index_dir = Path(settings.index_dir).as_posix().rstrip("/")
    return bool(index_dir) and (rel == index_dir or rel.startswith(f"{index_dir}/"))


def _candidates(root: Path, settings: Settings) -> tuple[list[str], list[SkippedFile]]:
    """Return every path the project claims, relative and sorted.

    Args:
        root: The resolved root of the project.
        settings: The settings, which name the directory of the index.

    Returns:
        The paths to consider, and the paths the walk refused to enter.
    """
    tracked = _git_paths(root)
    if tracked is not None:
        return tracked, []
    return _walk_paths(root, settings)


def _git_paths(root: Path) -> list[str] | None:
    """Return the tracked files of a git root, or ``None`` for a plain directory.

    ``-z`` because a path may carry a newline, and ``ls-files`` because the
    project's own opinion of what belongs to it is a better corpus than
    everything a walk would pick up.

    Args:
        root: The resolved root of the project.

    Returns:
        The paths relative to the root, sorted; or ``None`` when the root is
        not a repository, or git is not installed, or it refused to answer.
    """
    if not (root / ".git").exists():
        return None
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True,
            check=False,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    listed = completed.stdout.decode("utf-8", "surrogateescape").split("\0")
    return sorted(path for path in listed if path)


def _walk_paths(root: Path, settings: Settings) -> tuple[list[str], list[SkippedFile]]:
    """Walk a directory that is not a repository.

    The generated directories are pruned and counted once, with the reason
    ``ignored_dir``: counting every file of a ``.venv`` would report fifty
    thousand skips and teach the operator nothing.  A symlinked directory is
    pruned as well and counted as ``symlink_dir``, because a walk that follows
    them can loop.

    Args:
        root: The resolved root of the project.
        settings: The settings, which name the directory of the index — the
            one directory the walk always prunes, because a store that indexes
            itself is never fresh.

    Returns:
        The paths to consider, sorted, and the pruned directories.
    """
    paths: list[str] = []
    skipped: list[SkippedFile] = []

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        kept: list[str] = []
        for name in sorted(dirnames):
            full = Path(dirpath) / name
            rel = full.relative_to(root).as_posix()
            if name in Ignored.NAMES:
                skipped.append(SkippedFile(rel, Skip.IGNORED_DIR, "generated directory"))
                continue
            if name in Deny.DIRECTORIES:
                skipped.append(SkippedFile(rel, Skip.DENIED, "not part of the project"))
                continue
            if _under_index(rel, settings):
                skipped.append(SkippedFile(rel, Skip.IGNORED_DIR, "the index of the project"))
                continue
            if full.is_symlink():
                skipped.append(SkippedFile(rel, Skip.SYMLINK_DIR, "symlinked directory"))
                continue
            kept.append(name)
        dirnames[:] = kept

        for name in sorted(filenames):
            paths.append((Path(dirpath) / name).relative_to(root).as_posix())

    return sorted(paths), skipped


def _read(
    root: Path,
    rel: str,
    settings: Settings,
) -> CorpusFile | SkippedFile:
    """Read one candidate, or say why it is skipped.

    The order of the checks is the order of the report: the operator's own
    policy (``excluded``, ``ignored_dir``, ``denied``) before the shape of the
    file, and the shape before the failure to read it.

    Args:
        root: The resolved root of the project.
        rel: The path relative to the root, in POSIX form.
        settings: The settings, for the exclusions and the two limits.

    Returns:
        The file, or the skip that explains it.
    """
    if any(rel == prefix.rstrip("/") or rel.startswith(prefix) for prefix in settings.exclude):
        return SkippedFile(rel, Skip.EXCLUDED, "in TORVALDS_RAG_EXCLUDE")

    if _under_index(rel, settings):
        return SkippedFile(rel, Skip.IGNORED_DIR, "the index of the project")

    for part in rel.split("/")[:-1]:
        if part in Ignored.NAMES:
            return SkippedFile(rel, Skip.IGNORED_DIR, f"inside {part}/")
        if part in Deny.DIRECTORIES:
            return SkippedFile(rel, Skip.DENIED, f"inside {part}/")

    denial = _denied(rel)
    if denial:
        return SkippedFile(rel, Skip.DENIED, denial)

    full = root / rel
    try:
        resolved = full.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return SkippedFile(rel, Skip.UNREADABLE, exc.strerror or "cannot be resolved")

    if not resolved.is_relative_to(root):
        return SkippedFile(rel, Skip.OUTSIDE_ROOT, "a symlink that leaves the project")
    if not resolved.is_file():
        return SkippedFile(rel, Skip.NOT_A_FILE, "not a regular file")

    try:
        size = resolved.stat().st_size
    except OSError as exc:
        return SkippedFile(rel, Skip.UNREADABLE, exc.strerror or "cannot be measured")

    if size > settings.max_file_bytes:
        return SkippedFile(
            rel, Skip.TOO_LARGE, f"{size} bytes, over TORVALDS_RAG_MAX_FILE_BYTES"
        )

    try:
        with open(resolved, "rb") as handle:
            data = handle.read(settings.max_file_bytes + 1)
    except OSError as exc:
        return SkippedFile(rel, Skip.UNREADABLE, exc.strerror or "cannot be read")

    if len(data) > settings.max_file_bytes:
        return SkippedFile(
            rel, Skip.TOO_LARGE, f"over TORVALDS_RAG_MAX_FILE_BYTES ({settings.max_file_bytes})"
        )
    if b"\0" in data[:8192]:
        return SkippedFile(rel, Skip.BINARY, "a NUL byte in the first 8192 bytes")

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return SkippedFile(rel, Skip.UNREADABLE, f"not UTF-8 (byte {exc.start})")

    return CorpusFile(
        path=rel,
        text=text,
        size_bytes=size,
        content_hash=hashlib.sha256(data).hexdigest(),
    )


def _denied(rel: str) -> str:
    """Return why a path is denied, or an empty string when it is not.

    Args:
        rel: The path relative to the root, in POSIX form.

    Returns:
        One clause naming the rule that denied it, or ``""``.
    """
    for prefix in Deny.PATH_PREFIXES:
        if rel.startswith(prefix):
            return f"inside {prefix.rstrip('/')}/"

    name = rel.rsplit("/", 1)[-1].lower()
    if name == Deny.ENV_NAME or name.startswith(Deny.ENV_NAME + "."):
        return "an environment file"
    for suffix in Deny.SUFFIXES:
        if name.endswith(suffix):
            return f"a {suffix} file"
    for prefix in Deny.NAME_PREFIXES:
        if name.startswith(prefix):
            return f"a {prefix}* key"
    for word in Deny.WORDS:
        if word in name:
            return f"a name that says {word}"
    return ""
