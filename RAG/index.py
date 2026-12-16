"""Three verbs over one project, and the one truth they share.

**``build``** reads the corpus, chunks it, works out the plan, embeds and writes
the store and the manifest.  ``dry_run`` does everything except embed and write,
which is the command an operator runs before agreeing to spend six thousand
embedding calls.

**``search``** embeds the question, scans the matrix and returns the nearest
chunks.  An empty question, a missing index, an index of another embedder and an
index that no longer matches the project each raise their own typed error; none
of them returns ``[]`` with a shrug, because ``[]`` from a working index and
``[]`` from a broken one are the same string in a prompt and different facts to a
caller (section 9.3).

**``status``** says whether the index exists, when it was built, what it holds,
which files changed since, and the reason it is incompatible when it is.  It is
the same truth the other two read, so that an operator and a caller cannot
disagree about whether the index is usable.

**A build is incremental.**  The vectors of a chunk whose text is unchanged are
carried from the previous store by the hash of that text, so a checkout of the
project embeds nothing and one edited file costs the chunks of that file.  The
reuse of duplicate text *inside* one build is counted the same way.  An index of
another chunk size, overlap, format or embedder is not carried: its vectors are
not the same units, and a build over it is a full rebuild.

**``selftest``** is the operator's one command: six small files, a build, three
questions whose answers are known, and no file left behind.  It is ``True`` or
``False`` and an exit code, so it can be the smoke test of a CI job with no
model, no database and no network (section 7.9).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

from .chunker import Chunk, chunk_file
from .corpus import scan_corpus
from .embedder import Embedder, embedder_for, embedder_named
from .errors import (
    CorpusError,
    EmbedderMismatch,
    IndexCorrupt,
    IndexIncompatible,
    IndexMissing,
    IndexStale,
    ProjectRagError,
)
from .manifest import Format, Manifest
from .settings import Settings
from .store import NumpyStore, StoreFormat


@dataclass(frozen=True)
class BuildReport:
    """What a build did, or what it would do without writing anything.

    Attributes:
        files: The files of the corpus.
        chunks: The chunks they make.
        embedded: The vectors the build had to make — the embedding calls it
            costs.  A text that appears twice is one call.
        reused: The chunks that cost nothing, because a vector for their text
            was made by this same build.
        skipped: Every reason of the policy with its count, zeros included.
        corpus_chars: The characters of the corpus.
        corpus_tokens: The estimated tokens, four characters each.
        elapsed: The seconds the build took — or, for a dry run, the seconds the
            reading and the chunking took.
        embedder: The name of the embedder that made the vectors.
        dry_run: Whether the build reported and wrote nothing on purpose.
        written: Whether the store was written.  A rebuild of a project that has
            not changed writes nothing at all — not even the same bytes again —
            because the index that is already there is the index it would write.
    """

    files: int
    chunks: int
    embedded: int
    reused: int
    skipped: Mapping[str, int] = field(default_factory=dict)
    corpus_chars: int = 0
    corpus_tokens: int = 0
    elapsed: float = 0.0
    embedder: str = ""
    dry_run: bool = False
    written: bool = True


@dataclass(frozen=True)
class IndexStatus:
    """What the index holds, and how far it is from the project on disk.

    Attributes:
        exists: Whether there is an index to speak of.
        built_at: When it was built, ISO 8601 in UTC.
        files: The files the index holds.
        chunks: The chunks the index holds.
        embedder: The embedder it was built with.
        chunk_chars: The size of the chunks it holds.
        overlap_chars: The overlap it was built with.
        stale_files: The files that were added, changed or removed since the
            build — what a rebuild would have to look at.
        incompatible: The reason the index cannot be used with these settings,
            or ``None`` when it can.
        index_dir: The directory of the index, as the settings name it.
    """

    exists: bool
    built_at: str | None
    files: int
    chunks: int
    embedder: str | None
    chunk_chars: int | None
    overlap_chars: int | None
    stale_files: tuple[str, ...]
    incompatible: str | None
    index_dir: str

    @property
    def is_fresh(self) -> bool:
        """Return whether the index matches the project and these settings."""
        return self.exists and not self.stale_files and self.incompatible is None


class ProjectIndex:
    """The three verbs of the module, over one project.

    Attributes:
        settings: The settings of the project, frozen.
        embedder: The embedder this index embeds and searches with.  It is
            constructed on first use and not in the constructor, so that
            ``build(dry_run=True)`` and ``status()`` work on a machine where the
            embedding server is not running — the two commands that exist to be
            run before anything is embedded.
        embedder_name: The name the index records, which does not need the
            object: ``hash-256``, or ``ollama:nomic-embed-text``.
    """

    def __init__(
        self,
        root: Path = Path("."),
        *,
        embedder: Embedder | None = None,
        settings: Settings | None = None,
    ) -> None:
        """Open the index of a project, without touching the disk.

        Args:
            root: The project, when the settings are not given.
            embedder: The embedder to use, or ``None`` for the one the settings
                name.
            settings: The settings, when the caller has them already.  They win
                over *root*, because a caller that built them meant them.
        """
        self.settings = settings if settings is not None else Settings.from_env(root=Path(root))
        self._embedder: Embedder | None = embedder

    @property
    def embedder(self) -> Embedder:
        """Return the embedder, constructing the one the settings name on first use.

        Returns:
            The embedder of this index.

        Raises:
            ProjectRagError: The settings name an embedder this module cannot
                construct.
        """
        if self._embedder is None:
            self._embedder = embedder_for(self.settings)
        return self._embedder

    @embedder.setter
    def embedder(self, embedder: Embedder) -> None:
        """Set the embedder, for the caller that resolved it already."""
        self._embedder = embedder

    @property
    def embedder_name(self) -> str:
        """Return the name of the embedder, without constructing it."""
        return self._embedder.name if self._embedder is not None else self.settings.embedder_name

    @property
    def index_dir(self) -> str:
        """Return the directory of the index as a relative POSIX path."""
        return Path(self.settings.index_dir).as_posix()

    def build(self, *, dry_run: bool = False) -> BuildReport:
        """Build the index, or report what building it would cost.

        A build is incremental: it plans against the manifest of the index that
        exists and carries the vectors of every chunk whose text is unchanged, by
        the hash of that text.  A checkout of the project therefore embeds
        nothing and writes nothing, one edited file costs the chunks of that one
        file, and moving a paragraph between files costs nothing at all.

        An index that is not the same units — another chunk size, another overlap,
        another format or another embedder — is not carried.  A build over it is a
        full rebuild, which is the repair an operator asks for by running one.

        Args:
            dry_run: Read the corpus, chunk it and plan, but embed nothing and
                write nothing.

        Returns:
            The report of the build, with the vectors it had to make and the
            chunks it did not.

        Raises:
            CorpusError: The corpus cannot be read, is empty, or would make more
                chunks than ``Settings.max_chunks`` allows.
            ProjectRagError: The embedder refused, or returned something that is
                not one vector per text.
        """
        started = time.perf_counter()
        scan = scan_corpus(self.settings)
        chunks = {one.path: chunk_file(one.path, one.text, self.settings) for one in scan.files}

        previous, carried = self._previous()
        plan = previous.plan(
            scan,
            chunks,
            embedder=self.embedder_name,
            chunk_chars=self.settings.chunk_chars,
            overlap_chars=self.settings.overlap_chars,
        )

        if self.settings.max_chunks and plan.chunks > self.settings.max_chunks:
            raise CorpusError(
                f"the corpus would make {plan.chunks:,} chunks, over the cap of "
                f"{self.settings.max_chunks:,}",
                "raise TORVALDS_RAG_MAX_CHUNKS, or exclude more of the project",
            )

        report = BuildReport(
            files=scan.file_count,
            chunks=plan.chunks,
            embedded=plan.embedded,
            reused=plan.reused,
            skipped=scan.skipped_counts,
            corpus_chars=scan.chars,
            corpus_tokens=scan.tokens,
            elapsed=time.perf_counter() - started,
            embedder=self.embedder_name,
            dry_run=dry_run,
        )
        if dry_run:
            return report

        if plan.is_noop:
            return replace(report, written=False, elapsed=time.perf_counter() - started)

        ordered = [chunk for one in scan.files for chunk in chunks[one.path]]
        vectors, made = self._embed(ordered, carried)
        store = NumpyStore(self.embedder.dimensions, chunks=ordered, vectors=vectors)
        self._write(plan.next_manifest, store)
        return replace(
            report,
            embedded=made,
            reused=len(ordered) - made,
            elapsed=time.perf_counter() - started,
        )

    def search(self, query: str, k: int | None = None, *, strict: bool = True) -> list[Chunk]:
        """Return the chunks nearest to *query*, best first.

        Args:
            query: The question, in the words of the caller.
            k: How many chunks to return, or ``None`` for ``Settings.top_k``.
            strict: Whether to refuse an index that no longer matches the
                project.  The default is to refuse: an index that answers from a
                project that has moved is confident about the wrong thing, and
                the caller that knows better — the agent's adapter of phase E —
                says so explicitly.

        Returns:
            The nearest chunks, each carrying its score.

        Raises:
            ValueError: The query is empty, ``k`` is not positive, or the
                embedder returns a vector of the wrong length.
            IndexMissing: There is no index at ``Settings.index_dir``.
            IndexCorrupt: A file of the index cannot be read, or its files
                disagree with each other.
            IndexIncompatible: The index was built with another chunk size,
                overlap or format.
            EmbedderMismatch: The index was built with another embedder.
            IndexStale: The project changed since the build, and *strict* is
                true.  The files are carried, not only counted.
            ProjectRagError: The embedder refused.
        """
        text = query.strip()
        if not text:
            raise ValueError("the query is empty: there is nothing to look for")
        if k is not None and k < 1:
            raise ValueError(f"k must be at least 1, not {k}")

        index_path = self.settings.index_path
        if not (index_path / StoreFormat.META).is_file() or not (index_path / Format.NAME).is_file():
            raise IndexMissing(self.index_dir)

        meta = self._read_meta(index_path / StoreFormat.META)
        manifest = Manifest.load(index_path / Format.NAME)
        manifest.check_compatible(
            self.embedder_name, self.settings.chunk_chars, self.settings.overlap_chars
        )

        if strict:
            stale = self._stale_files(manifest)
            if stale:
                raise IndexStale(stale)

        store = NumpyStore.load(index_path)
        self._check_against(meta, manifest, store)
        if not store.chunks:
            raise IndexCorrupt(StoreFormat.CHUNKS, "it holds no chunks")

        vector = self.embedder.embed([text])[0]
        if len(vector) != self.embedder.dimensions:
            raise ValueError(
                f"the embedder returned {len(vector)} values, not {self.embedder.dimensions}"
            )
        return store.search(vector, k if k is not None else self.settings.top_k)

    def status(self) -> IndexStatus:
        """Return what the index holds and how far it is from the project.

        Returns:
            The status.  ``exists`` is false when there is no index, and the rest
            of the fields are empty rather than invented.

        Raises:
            IndexCorrupt: ``meta.json`` or the manifest exists and cannot be read.
            IndexIncompatible: ``meta.json`` was written by another version of
                this module.
            CorpusError: The corpus of the project cannot be read.
        """
        shown = self.index_dir
        index_path = self.settings.index_path
        meta_path = index_path / StoreFormat.META
        manifest_path = index_path / Format.NAME

        if not meta_path.is_file() or not manifest_path.is_file():
            return IndexStatus(
                exists=False,
                built_at=None,
                files=0,
                chunks=0,
                embedder=None,
                chunk_chars=None,
                overlap_chars=None,
                stale_files=(),
                incompatible=None,
                index_dir=shown,
            )

        meta = self._read_meta(meta_path)
        manifest = Manifest.load(manifest_path)

        incompatible: str | None = None
        try:
            manifest.check_compatible(
                self.embedder_name, self.settings.chunk_chars, self.settings.overlap_chars
            )
        except ProjectRagError as exc:
            incompatible = getattr(exc, "reason", "") or exc.message

        stale = () if incompatible else self._stale_files(manifest)
        return IndexStatus(
            exists=True,
            built_at=str(meta.get("built_at") or "") or None,
            files=manifest.file_count,
            chunks=manifest.chunk_count,
            embedder=manifest.embedder,
            chunk_chars=manifest.chunk_chars,
            overlap_chars=manifest.overlap_chars,
            stale_files=stale,
            incompatible=incompatible,
            index_dir=shown,
        )

    def _embed(
        self, chunks: Sequence[Chunk], carried: Mapping[str, np.ndarray] | None = None
    ) -> tuple[np.ndarray, int]:
        """Return the matrix of *chunks*, and how many vectors this call had to make.

        The store keeps one row per chunk, duplicates included, because a search
        returns chunks and not texts.  Three things therefore cost nothing: a text
        that appears twice in this build (one call), a chunk the previous build
        already embedded (*carried*, by the hash of its text), and every chunk of a
        file that did not change.

        The identity of a chunk is the sha256 of its own text and not of its path,
        so a paragraph moved from one file into another is still free.

        Args:
            chunks: Every chunk of the corpus, in the order the store keeps them.
            carried: The vectors of the previous build by chunk hash, or ``None``
                for a build with nothing to carry.

        Returns:
            The float32 matrix of ``(len(chunks), dimensions)``, and the number of
            vectors that had to be made — the embedding calls the build costs.

        Raises:
            ProjectRagError: The embedder returned a count or a length that
                disagrees with the protocol.  Order is part of the contract, and an
                embedder that breaks it would pair a text with a stranger's vector
                — the failure that makes a retrieval quietly wrong.
        """
        known = carried or {}

        first: dict[str, int] = {}
        texts: list[str] = []
        for chunk in chunks:
            if chunk.hash not in known and chunk.hash not in first:
                first[chunk.hash] = len(texts)
                texts.append(chunk.text)

        produced: Sequence[Sequence[float]] = ()
        if texts:
            produced = self.embedder.embed(texts)
            if len(produced) != len(texts):
                raise ProjectRagError(
                    f"the embedder returned {len(produced)} vectors for {len(texts)} texts",
                    "order and one-per-text are the contract of Embedder.embed",
                )

        matrix = np.zeros((len(chunks), self.embedder.dimensions), dtype=np.float32)
        for row, chunk in enumerate(chunks):
            vector = known[chunk.hash] if chunk.hash in known else produced[first[chunk.hash]]
            if len(vector) != self.embedder.dimensions:
                raise ProjectRagError(
                    f"the embedder returned a vector of {len(vector)} values, not "
                    f"{self.embedder.dimensions}",
                    "the dimensions of an embedder are a declaration, not a suggestion",
                )
            matrix[row] = np.asarray(vector, dtype=np.float32)
        return matrix, len(texts)

    def _previous(self) -> tuple[Manifest, dict[str, np.ndarray]]:
        """Return the manifest on disk, and its vectors, by chunk hash.

        The two are returned together because they are only useful together: a
        hash the manifest knows and the store does not hold is a hole, and a build
        embeds it rather than trusting the manifest about it.

        Nothing is carried out of an index that is not the same units.  A vector
        of 256 dimensions is not a vector of 768, a chunk of 500 characters is not
        a chunk of 1,000, an index of another format is not this one, and files
        that cannot be read are not a foundation — each of those is a full
        rebuild, which is also the repair an operator asks for by running a build.

        Returns:
            The manifest to plan against — empty when there is nothing usable on
            disk — and the vectors of the previous build by chunk hash.
        """
        empty = Manifest.empty(
            embedder=self.embedder_name,
            chunk_chars=self.settings.chunk_chars,
            overlap_chars=self.settings.overlap_chars,
        )
        directory = self.settings.index_path
        manifest_path = directory / Format.NAME
        if not manifest_path.is_file():
            return empty, {}

        try:
            previous = Manifest.load(manifest_path)
            previous.check_compatible(
                self.embedder_name, self.settings.chunk_chars, self.settings.overlap_chars
            )
            store = NumpyStore.load(directory)
        except ProjectRagError:
            return empty, {}

        return previous, {chunk.hash: row for chunk, row in zip(store.chunks, store.vectors)}

    def _write(self, manifest: Manifest, store: NumpyStore) -> None:
        """Write the index into a temporary directory and move it into place.

        A build into the directory itself would leave a half-written index for
        the agent to read while it is being written.  The build goes into
        ``<index>.tmp``, the previous index is moved to ``<index>.old``, and the
        two are renamed in an order that restores the old one when the second
        rename fails.

        Args:
            manifest: The manifest the build produced.
            store: The store of the build.

        Raises:
            OSError: The index directory cannot be written.
        """
        index_path = self.settings.index_path
        index_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = index_path.with_name(index_path.name + ".tmp")
        previous = index_path.with_name(index_path.name + ".old")

        shutil.rmtree(temporary, ignore_errors=True)
        temporary.mkdir(parents=True)
        moved = False

        try:
            manifest.save(temporary / Format.NAME)
            store.save(temporary)
            self._write_meta(temporary / StoreFormat.META, manifest, store)

            if index_path.exists():
                shutil.rmtree(previous, ignore_errors=True)
                os.replace(index_path, previous)
                moved = True

            try:
                os.replace(temporary, index_path)
            except BaseException:
                if moved and not index_path.exists():
                    os.replace(previous, index_path)
                raise
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
            shutil.rmtree(previous, ignore_errors=True)

    def _write_meta(self, path: Path, manifest: Manifest, store: NumpyStore) -> None:
        """Write ``meta.json``: what the build was, in six lines of JSON.

        Args:
            path: The file to write.
            manifest: The manifest of the same build.
            store: The store of the same build.

        Raises:
            OSError: The file cannot be written.
        """
        payload = {
            "format_version": StoreFormat.VERSION,
            "store": store.name,
            "embedder": manifest.embedder,
            "dimensions": store.dimensions,
            "chunk_chars": manifest.chunk_chars,
            "overlap_chars": manifest.overlap_chars,
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "files": manifest.file_count,
            "chunks": manifest.chunk_count,
        }
        serialized = json.dumps(payload, indent=2, sort_keys=True) + "\n"

        partial = path.with_name(path.name + ".partial")
        with open(partial, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(partial, path)

    def _read_meta(self, path: Path) -> dict[str, object]:
        """Read ``meta.json``.

        Args:
            path: The file to read.

        Returns:
            The payload.

        Raises:
            IndexCorrupt: The file cannot be read, is not JSON, or has no layout
                version.
            IndexIncompatible: The layout version is not the one this module
                writes.  A newer index is refused rather than misread.
        """
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise IndexCorrupt(StoreFormat.META, exc.strerror or "cannot be read") from None
        except json.JSONDecodeError as exc:
            raise IndexCorrupt(
                StoreFormat.META, f"not JSON: {exc.msg} at line {exc.lineno}"
            ) from None

        if not isinstance(payload, dict) or not isinstance(payload.get("format_version"), int):
            raise IndexCorrupt(StoreFormat.META, "no 'format_version'")
        if payload["format_version"] != StoreFormat.VERSION:
            raise IndexIncompatible(
                f"its format is version {payload['format_version']}, this module writes "
                f"version {StoreFormat.VERSION}"
            )
        return payload

    def _check_against(self, meta: Mapping[str, object], manifest: Manifest, store: NumpyStore) -> None:
        """Check that the three files of the index describe the same index.

        Args:
            meta: The payload of ``meta.json``.
            manifest: The manifest.
            store: The store.

        Raises:
            IndexCorrupt: The files disagree.  Half an index is not an index, and
                the disagreement names which file to delete.
        """
        recorded = str(meta.get("embedder") or "")
        if recorded != manifest.embedder:
            raise IndexCorrupt(
                StoreFormat.META,
                f"it says the index was built with {recorded}, the manifest says "
                f"{manifest.embedder}",
            )

        dimensions = meta.get("dimensions")
        if dimensions != store.dimensions:
            raise IndexCorrupt(
                StoreFormat.META,
                f"it says {dimensions} dimensions, the vectors have {store.dimensions}",
            )

        chunks = meta.get("chunks")
        if chunks != len(store.chunks):
            raise IndexCorrupt(
                StoreFormat.META,
                f"it says {chunks} chunks, the store holds {len(store.chunks)}",
            )

    def _stale_files(self, manifest: Manifest) -> tuple[str, ...]:
        """Return the files that were added, changed or removed since the build.

        The comparison is the content hash and not an mtime, and it needs no
        chunking: a file whose bytes are the same is the same file, whatever a
        ``git checkout`` did to its timestamp.

        Args:
            manifest: The manifest of the index.

        Returns:
            The relative paths that differ, sorted.

        Raises:
            CorpusError: The corpus cannot be read.
        """
        scan = scan_corpus(self.settings)
        on_disk = {one.path: one.content_hash for one in scan.files}

        changed = [
            rel
            for rel, digest in on_disk.items()
            if rel not in manifest.files or manifest.files[rel].content_hash != digest
        ]
        removed = [rel for rel in manifest.files if rel not in on_disk]
        return tuple(sorted(changed + removed))


def open_index(
    root: Path = Path("."),
    *,
    embedder: Embedder | None = None,
    settings: Settings | None = None,
) -> ProjectIndex:
    """Open the index of a project with the embedder it was built with.

    A caller that does not know which embedder the index holds should not have
    to guess: the name is in ``meta.json``, and this function reads it.  A
    caller that passes one gets the check of section 9.2 instead — a mismatch is
    a refusal and not a search that returns neighbours from another space.

    Args:
        root: The project, when the settings are not given.
        embedder: The embedder the caller intends to use, or ``None`` to adopt
            the one the index records.
        settings: The settings, when the caller has them already.

    Returns:
        The index, with its embedder set to the one it was built with.

    Raises:
        IndexMissing: There is no index at ``Settings.index_dir``.
        EmbedderMismatch: The caller's embedder is not the one the index records.
        ProjectRagError: The recorded embedder cannot be constructed by this
            module — a name it does not know.
    """
    index = ProjectIndex(root, embedder=embedder, settings=settings)
    meta_path = index.settings.index_path / StoreFormat.META
    if not meta_path.is_file():
        raise IndexMissing(index.index_dir)

    recorded = str(index._read_meta(meta_path).get("embedder") or "")
    if embedder is not None and embedder.name != recorded:
        raise EmbedderMismatch(recorded, embedder.name)

    index.embedder = embedder_named(recorded, index.settings)
    return index


def selftest(*, verbose: bool = False) -> bool:
    """Index six small files, ask three questions, and delete everything.

    The corpus is written into a temporary directory rather than shipped: a
    ``fixtures/`` directory inside the package is a directory that is indexed,
    copied, edited and eventually mistaken for source code, which is the answer
    the proposal gives to its sixth open question.

    Args:
        verbose: Whether to print the hits of every question.

    Returns:
        ``True`` when every question found its file in the top three, and
        ``False`` when the module failed, for any reason it can name.
    """
    print("RAG selftest")
    found_everything = False
    created = tempfile.TemporaryDirectory(prefix="RAG-selftest-")
    try:
        root = Path(created.name) / "project"
        root.mkdir()
        for rel, content in _selftest_corpus().items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="")

        settings = Settings(root=root, embedder="hash")
        index = ProjectIndex(settings=settings)
        report = index.build()

        print(f"  corpus      {report.files} files, {report.chunks} chunks, "
              f"~{report.corpus_tokens:,} tokens")
        print(f"  embedder    {report.embedder} (offline, deterministic)")
        print(
            f"  build       {report.files} files, {report.chunks} chunks, "
            f"{report.embedded} embedded, {report.reused} reused, {report.elapsed:.2f}s"
        )

        found = 0
        questions = _selftest_questions()
        for question, expected in questions:
            hits = index.search(question, k=3)
            if expected in [chunk.path for chunk in hits]:
                found += 1
            if verbose:
                shown = ", ".join(f"{chunk.path} ({chunk.score:.2f})" for chunk in hits)
                print(f"    {question!r} -> {shown or 'nothing'}")

        print(f"  search      {len(questions)} queries, {found}/{len(questions)} found in the top 3")
        found_everything = found == len(questions)
        return found_everything
    except ProjectRagError as exc:
        print(f"  failed      {exc.message}")
        if exc.hint:
            print(f"  hint        {exc.hint}")
        found_everything = False
        return False
    finally:
        created.cleanup()
        print("  cleanup     removed")
        print("  OK" if found_everything else "  FAILED")


def _selftest_corpus() -> dict[str, str]:
    """Return the six files the selftest indexes, and the reason for each.

    Returns:
        The relative path and content of every file.
    """
    return {
        "alpha.py": "def alpha(value):\n    return value * 2\n",
        "beta.py": "def beta(name):\n    return name.upper()\n",
        "gamma.py": "def gamma(path):\n    return Path(path).name\n",
        "retry.md": (
            "The retry loop backs off: after each failure the backoff doubles,\n"
            "and a retry stops after three attempts.\n"
        ),
        "window.md": (
            "The window is a thousand characters and the overlap a hundred, and\n"
            "the overlap is repeated at the start of the next window.\n"
        ),
        "unicode.txt": "héllo wörld — ünïcode\n",
    }


def _selftest_questions() -> tuple[tuple[str, str], ...]:
    """Return the questions whose answers the selftest knows.

    Each is built from words that appear in exactly one file, because the
    fixture embedder is lexical and a question it cannot answer would prove
    nothing but that (section 11).

    Returns:
        The question and the path that must come back in the top three.
    """
    return (
        ("retry backoff", "retry.md"),
        ("overlap window", "window.md"),
        ("beta upper", "beta.py"),
    )
