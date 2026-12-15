"""The retrieval of a project's code and documentation, as a package of its own.

This is **phase A** of ``docs/proposals/rag-module.md``: the corpus, the
chunker and the manifest, with their suite.  ``ProjectIndex``, ``search()``,
``selftest()``, the store and the two embedders are phase B; the tool that
gives them to the agent is phase E, in another package, importing this one.

The package is importable without the agent, without LlamaIndex and without
Ollama, and it holds no module-level state: everything is an argument.
``RAG/tests`` proves both, and it runs offline::

    from pathlib import Path

    from RAG import Settings, chunk_file, scan_corpus

    settings = Settings(root=Path("."))
    corpus = scan_corpus(settings)
    chunks = [chunk for one in corpus.files for chunk in chunk_file(one.path, one.text, settings)]
"""

from __future__ import annotations

from .chunker import Chunk, chunk_file, chunk_text
from .corpus import CorpusFile, CorpusScan, Estimate, Skip, SkippedFile, scan_corpus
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
from .manifest import ChunkRef, FileEntry, Format, IndexPlan, Manifest
from .settings import Settings

__all__ = [
    "Chunk",
    "ChunkRef",
    "CorpusError",
    "CorpusFile",
    "CorpusScan",
    "EmbedderMismatch",
    "EmbedderUnavailable",
    "Estimate",
    "FileEntry",
    "Format",
    "IndexCorrupt",
    "IndexIncompatible",
    "IndexMissing",
    "IndexPlan",
    "IndexStale",
    "Manifest",
    "ProjectRagError",
    "Settings",
    "Skip",
    "SkippedFile",
    "chunk_file",
    "chunk_text",
    "scan_corpus",
]
