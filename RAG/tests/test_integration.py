"""Phase C against a real model: the build of this project, and the ten questions.

This is the only file in the package that is allowed to be slow, to be skipped and
to have a language model in it.  Everything above it runs offline, and R2 holds
the model out of the offline half from the other side.

The ten questions are the ones ``investigate/project-awareness/INVESTIGATION_REPORT.md``
chose before any of this was built, each with the file that answers it, and they
are measured here rather than asserted to be good.  What the test asserts is the
floor of section 5 of ``IMPLEMENTATION_REPORT_phase_c.md``: the score phase C
measured, so that a change which makes retrieval worse than the day it was
published fails here instead of being discovered by an operator.

The index is built into ``.torvalds/.rag/rag-integration`` rather than into the
operator's own directory: a test that overwrites the index an operator built is a
test that has to be explained.  It is not removed afterwards either — a build of
this project costs a minute with the model, and phase B re-embeds the whole
corpus on every build, so the directory is a cache and not a leftover.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from RAG import NumpyStore, OllamaEmbedder, ProjectIndex, Settings, open_index
from RAG.errors import EmbedderUnavailable

pytestmark = pytest.mark.integration

#: The project under test: this repository.
ROOT = Path(__file__).resolve().parents[2]

#: Where the index of the integration run lives.  Inside the project, which is
#: what the settings require, and in a directory of its own, which is what the
#: operator's index requires.
INDEX_DIR = ".torvalds/.rag/rag-integration"

#: The ten questions of the investigation, each with the file that answers it.
QUESTIONS: tuple[tuple[str, str], ...] = (
    ("where are the tools of a query retrieved?", "agent_tool_retriever.py"),
    ("how is the context window trimmed?", "components/context_guard.py"),
    ("what does the agent do when the model returns 500 twice?", "components/llm_retry.py"),
    ("where does a skill body come from?", "components/skills.py"),
    ("how is the type of a project detected?", "project_manager/scanner.py"),
    ("which settings are read from the environment?", "components/config.py"),
    ("where is the MCP server configured?", "toolkits/mcp-toolkit/config.py"),
    ("what writes the log file and rotates it?", "components/file_logging.py"),
    ("how does the multi-window console talk to the agent?", "components/tui/state_bridge.py"),
    ("where is the CI gate?", "scripts/ci_test_gate.py"),
)

#: How many of the ten must be found in the top five.  The number is what phase C
#: measured (7 of 10), so this is a regression guard and not a claim of quality:
#: it says "no worse than the day it was published", and the report says plainly
#: which three are missed and where they land.
FLOOR = 7


@pytest.fixture(scope="module")
def real_index() -> ProjectIndex:
    """Build the index of this project with the model, or skip with a reason.

    Returns:
        The index, built and on disk.

    Raises:
        pytest.skip.Exception: The embedding server is not reachable.  A skipped
            integration test is the honest outcome of a machine with no model;
            a failed one would say the module is wrong when the machine is.
    """
    # The environment decides the address of the server and the model, so that an
    # operator (or a run without a server) points the test at what it has.  The
    # root and the index directory are the test's own and are not negotiable, and
    # ``ollama`` is forced: a fixture index would measure the fixture.
    settings = replace(
        Settings.from_env(root=ROOT),
        embedder="ollama",
        index_dir=INDEX_DIR,
        exclude=("tests/", "investigate/"),
    )
    index = ProjectIndex(settings=settings)

    try:
        index.embedder.embed(["a question, asked only to see whether the server is there"])
    except EmbedderUnavailable as exc:
        pytest.skip(f"no model to ask: {exc.message}")

    index.build()
    return index


def test_the_ten_questions_of_the_investigation(real_index: ProjectIndex) -> None:
    """The score of section 5, measured again: it may rise, and it may not fall."""
    ranks: list[int | None] = []

    for question, wanted in QUESTIONS:
        hits = real_index.search(question, k=5)
        rank = next((place for place, hit in enumerate(hits, start=1) if hit.path == wanted), None)
        ranks.append(rank)
        top = hits[0].path if hits else "-"
        print(f"{str(rank or '-'):>4s}  {wanted:34s} {top:40s} {question}")

    found = sum(1 for rank in ranks if rank is not None)
    print(f"\nfound in the top 5: {found}/{len(QUESTIONS)}")
    assert found >= FLOOR


def test_the_real_index_holds_vectors_of_the_declared_length(real_index: ProjectIndex) -> None:
    """768 is a declaration end to end: the model, the matrix and the meta file."""
    store = NumpyStore.load(real_index.settings.index_path)

    assert store.vectors.shape[1] == OllamaEmbedder.dimensions == 768
    assert store.vectors.shape[0] == len(store.chunks)


def test_the_model_is_recorded_and_adopted_on_open(real_index: ProjectIndex) -> None:
    """A caller that does not know the embedder does not have to guess it."""
    opened = open_index(settings=real_index.settings)

    assert opened.embedder_name == "ollama:nomic-embed-text"
    assert opened.embedder.name == "ollama:nomic-embed-text"
