"""The fixture corpus of this toolkit's tests, and the settings that point at it.

Three small files, one word that appears in exactly one of them, and an index
built with the fixture embedder of the engine — so the suite runs offline, with
no model, no network and no database, and the same bytes produce the same
counts on every machine.

Nothing here reads the environment of the machine: every settings object is
given what it needs, which is what makes the suite portable.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from RAG import ProjectIndex, Settings

from ..settings import ProjectRagSettings

#: The word that appears in exactly one file of the fixture corpus.
RARE_WORD = "trim_context_window"

#: The file that carries it.
RARE_FILE = "components/context_guard.py"

#: The files of the fixture corpus, and what is in them.
CORPUS = {
    "README.md": (
        "# The project\n"
        "\n"
        "A project about the trimming of a conversation, and about the tools the\n"
        "agent holds while it works.\n"
    ),
    RARE_FILE: (
        '"""The guard that keeps a conversation inside the window."""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "\n"
        "def trim_context_window(messages, tokens, limit=8192):\n"
        '    """Return the messages that fit in *limit* tokens."""\n'
        "    kept = []\n"
        "    for message in messages:\n"
        "        tokens -= message.tokens\n"
        "        if tokens < 0:\n"
        "            break\n"
        "        kept.append(message)\n"
        "    return kept\n"
    ),
    "docs/architecture.md": (
        "# The architecture\n"
        "\n"
        "The console draws three panes.  The retriever hands the model the tools\n"
        "that fit the question, and the cache answers a repeated request.\n"
    ),
}


@pytest.fixture()
def corpus(tmp_path: Path) -> Path:
    """Write the fixture corpus into a temporary directory, and return it."""
    for name, text in CORPUS.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture()
def settings(corpus: Path) -> ProjectRagSettings:
    """The settings of the agent, enabled, over the fixture corpus.

    The engine is given the fixture embedder and an index directory inside the
    temporary project, so nothing is written outside it.
    """
    engine = Settings(root=corpus, embedder="hash", index_dir=".index")
    return ProjectRagSettings(enabled=True, warm=True, engine=engine)


@pytest.fixture()
def built(settings: ProjectRagSettings) -> ProjectRagSettings:
    """The settings of an index that has been built over the fixture corpus."""
    ProjectIndex(settings=settings.engine).build()
    return settings
