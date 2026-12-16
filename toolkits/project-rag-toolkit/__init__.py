"""
Project RAG Toolkit - core package.

Home directory for the toolkit that gives the agent the retrieval of its own
project.  This package is the **library** half of the feature:

* the library half contains **no LlamaIndex import**, so it stays usable and
  testable on its own — and the engine it calls, :mod:`RAG`, is itself
  importable without the agent;
* the LlamaIndex adapter is a **submodule of this package** —
  ``agent_project_rag_toolkit.py`` — and imports this package.  It is the one
  module of the feature that knows about the framework, and it is imported on
  demand, so importing the library never pulls it in.

Importing this package
----------------------
The directory name contains a hyphen, which is not a valid Python identifier.
Use the alias registered by ``toolkits/__init__.py``::

    from toolkits.project_rag_toolkit import search_project, project_index_status

or load it explicitly::

    import importlib
    toolkit = importlib.import_module("toolkits.project-rag-toolkit")

Public API
----------

``ProjectRag``
    The two tools over one project, as text in and text out.

``ProjectRagSettings``
    What the agent is told about its own retrieval: whether it is on, whether
    an existing index is warmed at start-up, and the settings of the engine.

``search_project`` / ``project_index_status`` / ``warm_index``
    The same two tools, for a caller that has no settings of its own — a
    script, the command line, a test.

Why the name
------------
This is the adapter of ``RAG/``, and its two tools are the index half of the
"project awareness" of the older proposal
(``docs/proposals/project-aware-agent.md``, section 5), which planned one
``project-awareness-toolkit`` for the profile, the symbol map and the index.
The profile and the map were not built, and the index moved out to a package of
its own, so a toolkit named after all four layers would be a name that carries
one of them.  A toolkit of the profile and the map, when they exist, either
joins this one — and the name changes with it — or gets a name of its own.

Layout contract
---------------

::

    toolkits/
    |-- __init__.py                        # package root + import alias shim
    `-- project-rag-toolkit/               # <-- this directory
        |-- __init__.py                    # public API surface (this file)
        |-- settings.py                    # what the agent is told - the library half
        |-- tools.py                       # the two tools, as text - the library half
        |-- agent_project_rag_toolkit.py   # the LlamaIndex adapter - the only
        |                                  # LlamaIndex-dependent module in here
        |-- py.typed                       # PEP 561 marker
        `-- tests/                         # module-local tests (no __init__.py!)

Import rules
    * Use **relative imports** inside the package (``from .tools import ...``).
    * Nothing in the **library half** of this package may import LlamaIndex.

Test placement
    * The module-local ``tests/`` directory must **not** contain
      ``__init__.py``: with it, pytest resolves the test module against the
      *root* ``tests`` package and the relative imports fail.
    * The suite runs with ``--import-mode=importlib`` (set in ``pytest.ini``)
      and the test directory is listed in ``testpaths``.
"""

from __future__ import annotations

#: The canonical, import-safe alias for this package.
#:
#: The directory name contains a hyphen, so the package cannot be reached with
#: a plain ``import`` statement.  ``toolkits/__init__.py`` registers the alias
#: ``toolkits.project_rag_toolkit`` for it.  This attribute is the **code-level**
#: reference to that canonical name: a static reader — an IDE, an import
#: resolver, a linter, a packaging tool — can find the import path here without
#: having to execute the alias shim.
__toolkit_alias__ = "project_rag_toolkit"

from .settings import TOOL_TOP_K, ProjectRagSettings
from .tools import (
    HITS_HEADER,
    ProjectRag,
    project_index_status,
    render_chunks,
    search_project,
    warm_index,
)

__version__ = "0.1.0"

__all__ = [
    "HITS_HEADER",
    "ProjectRag",
    "ProjectRagSettings",
    "TOOL_TOP_K",
    "project_index_status",
    "render_chunks",
    "search_project",
    "warm_index",
    "__version__",
]
