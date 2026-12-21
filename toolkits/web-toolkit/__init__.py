"""
Web Toolkit - core package.

Home directory for the toolkit that gives the agent the web: the search of
:mod:`core.web_search` and the reader of :mod:`core.web_browser`, as five tools
of the agent.  This package is the **library** half of the feature:

* the library half contains **no LlamaIndex import**, so it stays usable and
  testable on its own - and the two core modules it adapts are themselves
  importable without the agent;
* the LlamaIndex adapter is a **submodule of this package** -
  ``agent_web_toolkit.py`` - and imports this package.  It is the one module of
  the feature that knows about the framework, and it is imported on demand, so
  importing the library never pulls it in.

Importing this package
----------------------
The directory name contains a hyphen, which is not a valid Python identifier.
Use the alias registered by ``toolkits/__init__.py``::

    from toolkits.web_toolkit import WebTools, WebToolkitSettings

or load it explicitly::

    import importlib
    toolkit = importlib.import_module("toolkits.web-toolkit")

Public API
----------

``WebTools``
    The five tools over one engine, one fetcher and one session, as text in and
    text out.

``WebToolkitSettings``
    What the agent is told about the web: the two switches, the page budget,
    the character budget, the cache, and the same-origin pause.

``web_search`` / ``web_open_page`` / ``web_follow`` / ``web_back`` / ``web_close``
    The same five tools, for a caller that has no settings of its own - a
    script, the command line, a test.

Why one toolkit and not two
---------------------------
Search and read are one capability with one menu row and one configuration
section; a user who says "look this up on the web" does not mean two of them.
The *session* is a separate object inside the toolkit, because a stateless
search does not have one.

The session itself lives in :mod:`core.web_browser.session` and not here, for
two reasons: a rendering backend replaces the fetcher and keeps the session
untouched, and the visited set needs
:func:`core.web_search.normalize.canonical_url` - one canonicaliser with two
callers, and the dependency runs ``browser -> search.normalize`` only.

Layout contract
---------------

::

    toolkits/
    |-- __init__.py                  # package root + import alias shim
    `-- web-toolkit/                 # <-- this directory
        |-- __init__.py              # public API surface (this file)
        |-- settings.py              # what the agent is told - the library half
        |-- tools.py                 # the five tools, as text - the library half
        |-- agent_web_toolkit.py     # the LlamaIndex adapter - the only
        |                            # LlamaIndex-dependent module in here
        |-- py.typed                 # PEP 561 marker
        `-- tests/                   # module-local tests (no __init__.py!)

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
#: ``toolkits.web_toolkit`` for it.  This attribute is the **code-level**
#: reference to that canonical name: a static reader - an IDE, an import
#: resolver, a linter, a packaging tool - can find the import path here without
#: having to execute the alias shim.
__toolkit_alias__ = "web_toolkit"

from .settings import (
    DEFAULT_CACHE_ENTRIES,
    DEFAULT_CACHE_TTL,
    DEFAULT_FOLLOW_SAME_ORIGIN,
    DEFAULT_MAX_CHARS,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    DEFAULT_MAX_TARGETS,
    WebToolkitSettings,
)
from .tools import (
    NOTICE_CLOSED,
    NOTICE_POINTERS,
    NOTICE_UNTRUSTED,
    WebTools,
    web_back,
    web_close,
    web_follow,
    web_open_page,
    web_search,
)

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_CACHE_ENTRIES",
    "DEFAULT_CACHE_TTL",
    "DEFAULT_FOLLOW_SAME_ORIGIN",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_PAGES",
    "DEFAULT_MAX_TARGETS",
    "NOTICE_CLOSED",
    "NOTICE_POINTERS",
    "NOTICE_UNTRUSTED",
    "WebToolkitSettings",
    "WebTools",
    "web_back",
    "web_close",
    "web_follow",
    "web_open_page",
    "web_search",
    "__version__",
]
