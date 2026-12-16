"""A corpus in ``tmp_path`` and an index in ``tmp_path`` — nothing else.

The fixtures of this module import nothing of the repository's root
``conftest.py``: the store of this suite is a temporary directory, and the
database of the agent is not a thing a retriever of a project's text needs
(rule R6 of ``docs/proposals/rag-module.md``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from RAG import Settings

from . import fixtures


@pytest.fixture
def corpus_root(tmp_path: Path) -> Path:
    """Return a project directory holding the fixture corpus."""
    root = tmp_path / "project"
    root.mkdir()
    fixtures.write_corpus(root)
    return root


@pytest.fixture
def settings(corpus_root: Path) -> Settings:
    """Return the default settings over the fixture corpus, with the fixture embedder.

    ``hash`` is the embedder of the offline suite: a name that never reaches
    for a model, so that a plan can be written and read without Ollama.

    The exclusions are the fixture project's own choice -- it keeps ``tests/``
    and ``investigate/`` in the tree to prove that an excluded prefix is
    skipped.  The module's default excludes nothing.
    """
    return Settings(
        root=corpus_root, exclude=("tests/", "investigate/"), embedder="hash"
    )
