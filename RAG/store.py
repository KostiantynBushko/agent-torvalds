"""A directory of files, scanned by brute force, and why that is enough.

The store is an ``N × D`` float32 matrix of unit vectors and a list of chunks,
one row per chunk.  A query is a matrix-vector product: at the size this project
measured — 6,110 chunks × 768 dimensions × 4 bytes — the matrix is 18 MB and a
query is 4.7 million multiply-adds, which is a fraction of a millisecond and two
orders of magnitude below the cost of the HTTP call that produced the query
vector.  An approximate index over six thousand vectors is a dependency bought
with nothing (section 13 of ``docs/proposals/rag-module.md``).

``Store`` is a protocol, so the Postgres store of the other proposal and a
future ``sqlite-vec`` are adapters behind it rather than rewrites of it.  None of
them is needed for this module to work, and the offline suite never loads one.

**Files.**  ``chunks.jsonl`` is one chunk per line — the path, the lines, the
text and the hash — and ``vectors.npy`` is the matrix, row *i* being the vector
of line *i*.  ``meta.json`` describes the build and is written by the index,
which is the only place that knows the settings; the store owns the names of all
three.  Each file is written through a ``.partial`` and an ``os.replace``, and
the directory is replaced as a whole by :class:`RAG.index.ProjectIndex`, so an
interrupted build leaves the previous index intact.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from .chunker import Chunk
from .errors import IndexCorrupt


class StoreFormat:
    """The names of the files of the index directory, and the layout version."""

    #: The version of the layout of the three files.  Raised when a field
    #: changes meaning, so that an old directory is refused rather than misread.
    VERSION = 1

    #: The description of the build: written by :mod:`RAG.index`.
    META = "meta.json"

    #: One chunk per line.
    CHUNKS = "chunks.jsonl"

    #: The matrix: float32, one row per line of :attr:`CHUNKS`.
    VECTORS = "vectors.npy"


class Store(Protocol):
    """What the index needs of a store, and nothing more.

    A second implementation attaches behind this: the index adds chunks,
    searches for neighbours and saves a directory, and it never assumes a
    matrix, a database or a file format.
    """

    name: str
    dimensions: int

    @property
    def chunks(self) -> tuple[Chunk, ...]:
        """Return the chunks, in the order their rows appear in the store."""
        ...

    def add(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        """Append chunks and their vectors."""
        ...

    def search(self, vector: Sequence[float], k: int) -> list[Chunk]:
        """Return the *k* nearest chunks, best first, each with its score."""
        ...

    def save(self, directory: Path) -> None:
        """Write the store into a directory that exists."""
        ...


class NumpyStore:
    """Brute-force cosine over a float32 matrix — the default store.

    Attributes:
        dimensions: The length of every vector, fixed at construction.
        name: The name this store writes into ``meta.json``.
    """

    #: Recorded in ``meta.json``; a store of another name is another format.
    name = "numpy"

    def __init__(
        self,
        dimensions: int,
        *,
        chunks: Sequence[Chunk] = (),
        vectors: np.ndarray | None = None,
    ) -> None:
        """Build a store, empty or from vectors that are already known.

        Args:
            dimensions: The length of every vector.
            chunks: The chunks, in the order their rows appear in *vectors*.
            vectors: The matrix, or ``None`` for an empty store.

        Raises:
            ValueError: The dimensions are not positive, or the matrix does not
                have one row per chunk.  A caller that reached here with the
                wrong shape is a caller with a bug, not a store with a corrupt
                file — a corrupt file raises :class:`IndexCorrupt` on load.
        """
        if dimensions < 1:
            raise ValueError(f"dimensions must be at least 1, not {dimensions}")
        self.dimensions = dimensions
        self._chunks: list[Chunk] = list(chunks)

        if vectors is None:
            self._vectors = np.zeros((0, dimensions), dtype=np.float32)
        else:
            matrix = np.asarray(vectors, dtype=np.float32)
            if matrix.ndim != 2 or matrix.shape[1] != dimensions:
                raise ValueError(
                    f"vectors must be a matrix of shape (n, {dimensions}), not {matrix.shape}"
                )
            if matrix.shape[0] != len(self._chunks):
                raise ValueError(
                    f"vectors holds {matrix.shape[0]} rows and there are "
                    f"{len(self._chunks)} chunks"
                )
            self._vectors = matrix

        self._norms = self._compute_norms()

    @property
    def chunks(self) -> tuple[Chunk, ...]:
        """Return the chunks, in the order of the rows."""
        return tuple(self._chunks)

    @property
    def vectors(self) -> np.ndarray:
        """Return the matrix — read-only for a caller that wants to look."""
        return self._vectors

    def add(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        """Append chunks and their vectors.

        Args:
            chunks: The chunks to append, in order.
            vectors: One vector per chunk, each of :attr:`dimensions` floats.

        Raises:
            ValueError: The counts disagree, or a vector has the wrong length.
        """
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks and {len(vectors)} vectors")
        if not chunks:
            return

        matrix = np.asarray(vectors, dtype=np.float32)
        if matrix.ndim != 2 or matrix.shape != (len(chunks), self.dimensions):
            raise ValueError(
                f"vectors must be a matrix of shape ({len(chunks)}, {self.dimensions}), "
                f"not {matrix.shape}"
            )

        self._chunks.extend(chunks)
        self._vectors = np.vstack((self._vectors, matrix))
        self._norms = self._compute_norms()

    def search(self, vector: Sequence[float], k: int) -> list[Chunk]:
        """Return the *k* chunks nearest to *vector*, best first.

        The similarity is the cosine of the angle, which for the unit vectors an
        embedder returns is their dot product; the division is kept because a
        store loaded from disk is not proof of normalization.

        Args:
            vector: The query vector.
            k: How many chunks to return.  ``0`` returns nothing.

        Returns:
            The nearest chunks, each carrying its score, ordered by descending
            score and, among equal scores, by the order of the store — so that
            two identical runs print the same list.

        Raises:
            ValueError: The vector has the wrong length, or *k* is negative.
        """
        if k < 0:
            raise ValueError(f"k must not be negative, not {k}")
        query = np.asarray(vector, dtype=np.float32).reshape(-1)
        if query.shape[0] != self.dimensions:
            raise ValueError(
                f"the query has {query.shape[0]} values, the store holds {self.dimensions}"
            )
        if not self._chunks or k == 0:
            return []

        query_norm = float(np.linalg.norm(query))
        if not query_norm:
            scores = np.zeros(len(self._chunks), dtype=np.float32)
        else:
            scores = (self._vectors @ query) / (self._norms * query_norm + np.float32(1e-12))

        order = np.argsort(-scores, kind="stable")[: min(k, len(self._chunks))]
        return [
            self._chunks[int(position)].with_score(float(scores[int(position)]))
            for position in order
        ]

    def save(self, directory: Path) -> None:
        """Write ``chunks.jsonl`` and ``vectors.npy`` into *directory*.

        Each file is written through a ``.partial`` and replaced, so a reader
        never sees half a line.  The directory itself is replaced by the caller.

        Args:
            directory: The directory to write into; it must exist.

        Raises:
            OSError: The directory cannot be written.
        """
        chunks_path = directory / StoreFormat.CHUNKS
        partial_chunks = chunks_path.with_name(chunks_path.name + ".partial")
        with open(partial_chunks, "w", encoding="utf-8", newline="\n") as handle:
            for chunk in self._chunks:
                handle.write(
                    json.dumps(
                        {
                            "path": chunk.path,
                            "start_line": chunk.start_line,
                            "end_line": chunk.end_line,
                            "text": chunk.text,
                            "hash": chunk.hash,
                        },
                        ensure_ascii=False,
                    )
                )
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(partial_chunks, chunks_path)

        vectors_path = directory / StoreFormat.VECTORS
        partial_vectors = vectors_path.with_name(vectors_path.name + ".partial")
        with open(partial_vectors, "wb") as handle:
            np.save(handle, self._vectors)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(partial_vectors, vectors_path)

    @classmethod
    def load(cls, directory: Path) -> NumpyStore:
        """Read a store from a directory that an earlier build wrote.

        Args:
            directory: The directory of the index.

        Returns:
            The store, with the chunks in the order of their rows.

        Raises:
            IndexCorrupt: A file is missing, is not what it claims to be, or the
                two disagree about how many rows there are.  A store that
                silently drops the rows it cannot read answers every query with
                the chunks it happened to keep, which is worse than refusing.
        """
        chunks = cls._load_chunks(directory / StoreFormat.CHUNKS)
        vectors = cls._load_vectors(directory / StoreFormat.VECTORS)

        if vectors.shape[0] != len(chunks):
            raise IndexCorrupt(
                StoreFormat.VECTORS,
                f"it holds {vectors.shape[0]} rows and {StoreFormat.CHUNKS} holds "
                f"{len(chunks)} chunks",
            )
        return cls(vectors.shape[1], chunks=chunks, vectors=vectors)

    @staticmethod
    def _load_chunks(path: Path) -> list[Chunk]:
        """Read the chunks, one JSON object per line.

        Args:
            path: The file to read.

        Returns:
            The chunks, in the order of the file.

        Raises:
            IndexCorrupt: The file cannot be read, or a line is not a chunk.
        """
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise IndexCorrupt(StoreFormat.CHUNKS, exc.strerror or "cannot be read") from None

        chunks: list[Chunk] = []
        for number, line in enumerate(raw.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                chunks.append(
                    Chunk(
                        path=str(payload["path"]),
                        start_line=int(payload["start_line"]),
                        end_line=int(payload["end_line"]),
                        text=str(payload["text"]),
                        hash=str(payload["hash"]),
                    )
                )
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise IndexCorrupt(
                    StoreFormat.CHUNKS, f"line {number} is not a chunk: {exc}"
                ) from None
        return chunks

    @staticmethod
    def _load_vectors(path: Path) -> np.ndarray:
        """Read the matrix.

        Args:
            path: The file to read.

        Returns:
            A two-dimensional float32 matrix, one row per chunk.

        Raises:
            IndexCorrupt: The file cannot be read, is truncated, or is not a
                matrix.  ``numpy`` says "cannot reshape array" for a truncated
                file; the operator gets the name of the file instead.
        """
        try:
            matrix = np.load(path, allow_pickle=False)
        except (OSError, ValueError, EOFError) as exc:
            raise IndexCorrupt(StoreFormat.VECTORS, f"cannot be read: {exc}") from None

        if matrix.ndim != 2:
            raise IndexCorrupt(
                StoreFormat.VECTORS, f"it is not a matrix of vectors: shape {matrix.shape}"
            )
        return np.asarray(matrix, dtype=np.float32)

    def _compute_norms(self) -> np.ndarray:
        """Return the length of every row, as a float32 column of the same height.

        Returns:
            One norm per row; a row of zeros has the norm zero and scores zero
            against every query rather than raising.
        """
        return np.linalg.norm(self._vectors, axis=1).astype(np.float32)
