"""Content hashes, and what changed since the build.

For every file the manifest keeps the sha256 of its **bytes** and the list of
its chunks (``hash``, ``start_line``, ``end_line``).  The index is the union of
those lists, and the difference between two manifests is the whole of the
incremental rebuild.

**Changed** is a content hash that is not in the manifest, or is a different
one.  **Reused** is a chunk whose hash is already there: nobody embeds it
again.  **Deleted** is a manifest entry with no file.

``mtime`` is rejected outright, and the reason is in this repository's own
history: a ``git checkout`` rewrites every timestamp and changes no content,
and a ``touch`` changes the timestamp of nothing that matters.  A git blob
hash is the other candidate and it is the same information; it is declined
because it costs a subprocess and fails outside a git root, and the content
hash does neither.

The manifest also records ``format_version``, the name of the embedder and the
two sizes of the chunker.  A manifest that disagrees with the running settings
is **incompatible** and not stale: chunks of a different size are different
chunks, and reusing them is not reuse (section 9.2).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from .chunker import Chunk
from .corpus import CorpusScan
from .errors import EmbedderMismatch, IndexCorrupt, IndexIncompatible


class Format:
    """The version of the files of the index, and the name of the manifest."""

    #: The version of the layout of ``manifest.json``.  Raised when a field
    #: changes meaning, so that an old file is refused rather than misread.
    VERSION = 1

    #: The name of the file, inside the directory of the index.
    NAME = "manifest.json"


@dataclass(frozen=True)
class ChunkRef:
    """Where one chunk of one file is, and which chunk it is.

    Attributes:
        hash: The identity of the chunk — the sha256 of its text.
        start_line: The first line of the chunk, counted from 1.
        end_line: The last line of the chunk, counted from 1 and inclusive.
    """

    hash: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class FileEntry:
    """One file of the corpus as the manifest records it.

    Attributes:
        content_hash: The sha256 of the bytes of the file.
        chunks: The chunks of the file, in order.
    """

    content_hash: str
    chunks: tuple[ChunkRef, ...]


@dataclass(frozen=True)
class Manifest:
    """What the index was built from, and out of which chunks.

    Attributes:
        embedder: The name of the embedder that produced the vectors.
        chunk_chars: The size of the chunks the index holds.
        overlap_chars: The overlap the index was built with.
        files: The path of every file of the corpus, relative and in POSIX
            form, mapped to its entry.
        format_version: The version of the layout of the file on disk.
    """

    embedder: str
    chunk_chars: int
    overlap_chars: int
    files: Mapping[str, FileEntry] = field(default_factory=dict)
    format_version: int = Format.VERSION

    @property
    def file_count(self) -> int:
        """Return the number of files the manifest records."""
        return len(self.files)

    @property
    def chunk_count(self) -> int:
        """Return the number of chunks the manifest records."""
        return sum(len(entry.chunks) for entry in self.files.values())

    @property
    def chunk_hashes(self) -> frozenset[str]:
        """Return every chunk identity the index already holds a vector for."""
        return frozenset(
            chunk.hash for entry in self.files.values() for chunk in entry.chunks
        )

    def check_compatible(self, embedder: str, chunk_chars: int, overlap_chars: int) -> None:
        """Compare the manifest with the settings of this run.

        Args:
            embedder: The name of the embedder the caller would use.
            chunk_chars: The chunk size of the caller.
            overlap_chars: The overlap of the caller.

        Raises:
            IndexIncompatible: The layout or the chunk sizes disagree.
            EmbedderMismatch: The embedder disagrees.  Vectors of two
                different spaces are silently comparable and confidently
                wrong, so a mismatch is a refusal and not a re-embed.
        """
        if self.format_version != Format.VERSION:
            raise IndexIncompatible(
                f"its format is version {self.format_version}, this module writes "
                f"version {Format.VERSION}"
            )
        if self.chunk_chars != chunk_chars or self.overlap_chars != overlap_chars:
            raise IndexIncompatible(
                f"it was built with chunk_chars={self.chunk_chars}, "
                f"overlap_chars={self.overlap_chars}; this run uses "
                f"chunk_chars={chunk_chars}, overlap_chars={overlap_chars}"
            )
        if self.embedder != embedder:
            raise EmbedderMismatch(self.embedder, embedder)

    def plan(
        self,
        scan: CorpusScan,
        chunks: Mapping[str, Sequence[Chunk]],
        *,
        embedder: str,
        chunk_chars: int,
        overlap_chars: int,
    ) -> IndexPlan:
        """Work out what a build would have to do, and what it would cost.

        Args:
            scan: The corpus of the project as it is on disk now.
            chunks: The chunks of every file of the corpus, by path.
            embedder: The name of the embedder the build would use.
            chunk_chars: The chunk size of the build.
            overlap_chars: The overlap of the build.

        Returns:
            The plan: which files were added, changed, removed and unchanged,
            which chunk identities must be embedded, and the manifest that
            would be written.

        Raises:
            IndexIncompatible: The chunk sizes or the layout disagree.
            EmbedderMismatch: The embedder disagrees.
        """
        self.check_compatible(embedder, chunk_chars, overlap_chars)

        added: list[str] = []
        changed: list[str] = []
        unchanged: list[str] = []
        next_files: dict[str, FileEntry] = {}
        embedded_hashes: list[str] = []
        to_embed: set[str] = set()
        embedded = 0
        reused = 0

        known = self.chunk_hashes

        for one in scan.files:
            refs = tuple(
                ChunkRef(chunk.hash, chunk.start_line, chunk.end_line) for chunk in chunks[one.path]
            )
            next_files[one.path] = FileEntry(one.content_hash, refs)

            previous = self.files.get(one.path)
            if previous is None:
                added.append(one.path)
            elif previous.content_hash != one.content_hash:
                changed.append(one.path)
            else:
                unchanged.append(one.path)

            for chunk in chunks[one.path]:
                if chunk.hash in known or chunk.hash in to_embed:
                    reused += 1
                    continue
                to_embed.add(chunk.hash)
                embedded_hashes.append(chunk.hash)
                embedded += 1

        removed = tuple(sorted(set(self.files) - set(next_files)))

        return IndexPlan(
            added=tuple(sorted(added)),
            changed=tuple(sorted(changed)),
            removed=removed,
            unchanged=tuple(sorted(unchanged)),
            chunks=sum(len(refs) for refs in (entry.chunks for entry in next_files.values())),
            embedded=embedded,
            reused=reused,
            embedded_hashes=tuple(embedded_hashes),
            next_manifest=Manifest(
                embedder=embedder,
                chunk_chars=chunk_chars,
                overlap_chars=overlap_chars,
                files=next_files,
                format_version=Format.VERSION,
            ),
        )

    @classmethod
    def empty(cls, *, embedder: str, chunk_chars: int, overlap_chars: int) -> Manifest:
        """Return the manifest of an index that holds nothing yet."""
        return cls(
            embedder=embedder,
            chunk_chars=chunk_chars,
            overlap_chars=overlap_chars,
            files={},
            format_version=Format.VERSION,
        )

    @classmethod
    def load(cls, path: Path) -> Manifest:
        """Read a manifest from disk.

        Args:
            path: The file to read.

        Returns:
            The manifest.

        Raises:
            IndexCorrupt: The file cannot be read, is not JSON, or is not the
                shape this module writes.
        """
        name = path.name
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise IndexCorrupt(name, exc.strerror or "cannot be read") from None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise IndexCorrupt(name, f"not JSON: {exc.msg} at line {exc.lineno}") from None

        if not isinstance(payload, dict) or not isinstance(payload.get("files"), dict):
            raise IndexCorrupt(name, "no 'files' object")

        try:
            files = {
                str(rel): FileEntry(
                    content_hash=str(entry["content_hash"]),
                    chunks=tuple(
                        ChunkRef(
                            hash=str(chunk["hash"]),
                            start_line=int(chunk["start_line"]),
                            end_line=int(chunk["end_line"]),
                        )
                        for chunk in entry["chunks"]
                    ),
                )
                for rel, entry in payload["files"].items()
            }
            return cls(
                embedder=str(payload["embedder"]),
                chunk_chars=int(payload["chunk_chars"]),
                overlap_chars=int(payload["overlap_chars"]),
                files=files,
                format_version=int(payload.get("format_version", 0)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise IndexCorrupt(name, f"a field is missing or of the wrong type: {exc}") from None

    def save(self, path: Path) -> None:
        """Write the manifest, atomically.

        A build that is interrupted leaves the previous manifest intact: it
        is the only behaviour acceptable for a file the agent may read while
        it is being written.

        Args:
            path: The file to write.

        Raises:
            OSError: The directory cannot be written.
        """
        payload = {
            "format_version": self.format_version,
            "embedder": self.embedder,
            "chunk_chars": self.chunk_chars,
            "overlap_chars": self.overlap_chars,
            "files": {
                rel: {
                    "content_hash": entry.content_hash,
                    "chunks": [
                        {
                            "hash": chunk.hash,
                            "start_line": chunk.start_line,
                            "end_line": chunk.end_line,
                        }
                        for chunk in entry.chunks
                    ],
                }
                for rel, entry in sorted(self.files.items())
            },
        }
        serialized = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".partial")
        with open(partial, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.replace(partial, path)
        except OSError:
            partial.unlink(missing_ok=True)
            raise


@dataclass(frozen=True)
class IndexPlan:
    """What a build would do, worked out before a single embedding is paid for.

    Attributes:
        added: The files that are not in the index yet.
        changed: The files whose content hash is different.
        removed: The files that are in the index and not on disk.
        unchanged: The files whose content hash is the same.
        chunks: The number of chunks the rebuilt index would hold.
        embedded: The number of vectors the build must make — the embedding
            calls it costs.  A chunk whose text appears twice is one call.
        reused: The number of chunks that cost nothing, because a vector for
            their text is already in the index or was queued by this build.
        embedded_hashes: The identities that must be embedded, in the order
            they first appear — the work of the build, and nothing else.
        next_manifest: The manifest the build would write.
    """

    added: tuple[str, ...]
    changed: tuple[str, ...]
    removed: tuple[str, ...]
    unchanged: tuple[str, ...]
    chunks: int
    embedded: int
    reused: int
    embedded_hashes: tuple[str, ...]
    next_manifest: Manifest

    @property
    def file_count(self) -> int:
        """Return the number of files the rebuilt index would hold."""
        return len(self.added) + len(self.changed) + len(self.unchanged)

    @property
    def is_noop(self) -> bool:
        """Return whether the index already matches the project.

        A build with nothing to embed is a build that writes nothing: an
        incremental rebuild after a checkout must not touch the store.
        """
        return not self.added and not self.changed and not self.removed
