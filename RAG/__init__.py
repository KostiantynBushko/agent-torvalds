"""The retrieval of a project's code and documentation, as a package of its own.

This is **phases A to D** of ``docs/proposals/rag-module.md``: the corpus, the
chunker, the manifest, the store, the fixture embedder and the real one, the
three verbs, the four commands and the incremental rebuild.  The tool that gives
this to the agent is phase E, in another package, importing this one:
``toolkits/project-rag-toolkit/``.  The engine never learns that the agent
exists, which is what lets the whole of it be tested alone.

The package is importable without the agent, without LlamaIndex and without
Ollama, and it holds no module-level state: everything is an argument.
``RAG/tests`` proves both, and it runs offline::

    from pathlib import Path

    from RAG import ProjectIndex, Settings, open_index

    index = ProjectIndex(Settings(root=Path("."), embedder="hash"))
    index.build()
    for chunk in index.search("how is the context window trimmed", k=5):
        print(chunk.location, chunk.score)

``python -m RAG selftest`` is the same thing on six files that ship nowhere, in
under a second, with no model and no network.
"""

from __future__ import annotations

from .chunker import Chunk, chunk_file, chunk_text
from .corpus import CorpusFile, CorpusScan, Estimate, Skip, SkippedFile, scan_corpus
from .embedder import Embedder, HashEmbedder, OllamaEmbedder, embedder_for, embedder_named
from .errors import (
    CorpusError,
    EmbedderMismatch,
    EmbedderUnavailable,
    IndexCorrupt,
    IndexIncompatible,
    IndexMissing,
    IndexStale,
    ProjectRagError,
)
from .index import BuildReport, IndexStatus, ProjectIndex, open_index, selftest
from .manifest import ChunkRef, FileEntry, Format, IndexPlan, Manifest
from .settings import Settings
from .store import NumpyStore, Store, StoreFormat

__all__ = [
    "BuildReport",
    "Chunk",
    "ChunkRef",
    "CorpusError",
    "CorpusFile",
    "CorpusScan",
    "Embedder",
    "EmbedderMismatch",
    "EmbedderUnavailable",
    "Estimate",
    "FileEntry",
    "Format",
    "HashEmbedder",
    "IndexCorrupt",
    "IndexIncompatible",
    "IndexMissing",
    "IndexPlan",
    "IndexStale",
    "IndexStatus",
    "Manifest",
    "NumpyStore",
    "OllamaEmbedder",
    "ProjectIndex",
    "ProjectRagError",
    "Settings",
    "Skip",
    "SkippedFile",
    "Store",
    "StoreFormat",
    "chunk_file",
    "chunk_text",
    "embedder_for",
    "embedder_named",
    "open_index",
    "scan_corpus",
    "selftest",
]
