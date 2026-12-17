"""Project RAG Toolkit - the LlamaIndex agent adapter.

This module is the **agent-facing half** of the project RAG.  It turns the two
callers of :mod:`tools` into LlamaIndex ``FunctionTool`` objects, so the model
can ask the project a question and find out where the answer lives.

It is the **only** module of the toolkit that knows about LlamaIndex.  The
library half — :mod:`settings` and :mod:`tools` — imports :mod:`RAG` and
nothing of the framework, so the retrieval stays usable, and testable, on its
own; that is the contract ``RAG/tests/test_standalone.py`` holds the engine to,
and this package keeps the same boundary on the other side.

Importing this adapter
----------------------

The toolkit lives in a hyphenated directory (``toolkits/project-rag-toolkit/``),
which is not a valid Python identifier, so it is reached through the alias that
``toolkits/__init__.py`` registers::

    from toolkits.project_rag_toolkit.agent_project_rag_toolkit import get_all_tools

The two tools
-------------

``search_project``
    The chunks of the project nearest to a question, each headed by
    ``path:first-last``, with the text below it.  Locations and text, never a
    synthesized answer: the model reads the file when the chunk is not enough.

``project_index_status``
    Whether there is an index, what it holds, when it was built, and which
    files have changed since.  The place the model looks when a search fails or
    looks out of date.

The index is **off by default** (``TORVALDS_PROJECT_INDEX``).  A project whose
index was never built is a project where the agent would call a tool that can
only say "there is no index" — so the tools are not given to it at all, and the
agent behaves exactly as it did before this toolkit existed.

Category: Project Knowledge
Retriever Keywords: project, code, documentation, search, retrieve, index, where, which file, implement, explain
"""

from __future__ import annotations

import logging
from typing import List, Optional

from llama_index.core.tools import FunctionTool

# The library half is imported with a *relative* import: the only form that
# resolves both inside this repository (where the directory name carries a
# hyphen) and in a standalone installation of the package.
from .settings import ProjectRagSettings
from .tools import project_index_status as _project_index_status
from .tools import search_project as _search_project
from .tools import warm_index as _warm_index

logger = logging.getLogger(__name__)

__all__ = [
    "logger",
    "get_all_tools",
    "search_project",
    "project_index_status",
    "reset_settings",
]

#: The settings of this process, read on the first call and kept.
#:
#: A tool is handed to LlamaIndex as a plain function, so it cannot carry its
#: settings in a keyword argument: pydantic turns every parameter of the
#: signature into a field of the schema, and a field the model can set is a
#: field the model can get wrong.  The settings are therefore read once, here,
#: and ``reset_settings`` is the seam the tests use.
_SETTINGS: Optional[ProjectRagSettings] = None


def _settings() -> ProjectRagSettings:
    """Return the settings of this process, reading them once.

    Returns:
        The settings, from the environment on the first call.
    """
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = ProjectRagSettings.from_env()
    return _SETTINGS


def reset_settings() -> None:
    """Forget the settings read at start-up.

    The tests use it to run the same adapter against another environment
    without a second process.  Nothing in the agent calls it.
    """
    global _SETTINGS
    _SETTINGS = None


def search_project(query: str, k: int = 0) -> str:
    """Search the code and documentation of this project for a question.

    Use it to find out **which** file explains or implements something, before
    reading the file.  The answer is a list of the chunks nearest to the
    question, each headed by ``path:first-last`` with its text below; read the
    file at that location when the chunk is not enough.  The tool returns
    locations and text and never a written answer, so there is nothing here to
    trust that the source does not say.

    Args:
        query: The question, in your own words — the words a file would carry
            work better than a sentence about them.
        k: How many chunks to return; ``0`` means the configured number, which
            is 3.

    Returns:
        The chunks, best first, or one sentence saying why the index could not
        answer and what to do about it.

    Category: Project Knowledge
    """
    return _search_project(query, None if k <= 0 else k, settings=_settings())


def project_index_status() -> str:
    """Report the state of the index this project is searched through.

    Use it when a search fails, or when the answer you got names a file you
    cannot find: it says whether there is an index at all, what it holds, when
    it was built, and which files have changed since it was built.  A search
    over a stale index still answers, and says that it is behind the project.

    Returns:
        One or two sentences about the index.

    Category: Project Knowledge
    """
    return _project_index_status(settings=_settings())


def get_all_tools() -> List[FunctionTool]:
    """Return the tools of the project RAG, for the retriever of the agent.

    The tools go to the **retriever** and not to the prompt: their schemas are
    paid on every request if they sit in the prompt, for a knowledge layer that
    most requests never touch.

    Two decisions are taken here, at the start of a session:

    * an index that **already exists** is brought up to date, because a build
      of a project that has not changed embeds nothing and takes a quarter of a
      second, and an answer from yesterday's project is a wrong answer that
      looks right;
    * the **first** index is never built here.  It is thousands of embedding
      calls, and a first run that spends them without being asked is a first
      run that looks broken.

    Returns:
        The two tools, or an empty list when ``TORVALDS_PROJECT_INDEX`` is not
        set — which is the default.
    """
    settings = _settings()
    if not settings.enabled:
        logger.info(
            "the project index is off: set TORVALDS_PROJECT_INDEX=true to give the "
            "agent the retrieval of its project"
        )
        return []

    note = _warm_index(settings=settings)
    if note:
        logger.info("%s", note)

    return [
        FunctionTool.from_defaults(
            fn=search_project,
            description=(
                "Search the code and documentation of this project for the parts nearest "
                "to a question. Use it to find which file explains or implements something, "
                "before reading the file. It returns locations (path:first-last) and the "
                "text itself, never a written answer. Category: Project Knowledge"
            ),
        ),
        FunctionTool.from_defaults(
            fn=project_index_status,
            description=(
                "Report the state of the project index: what it holds, when it was built, "
                "and which files have changed since. Use it when a search fails or looks "
                "out of date. Category: Project Knowledge"
            ),
        ),
    ]
