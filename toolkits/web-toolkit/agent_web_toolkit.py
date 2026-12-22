"""Web Toolkit - the LlamaIndex agent adapter.

This module is the **agent-facing half** of the web toolkit.  It turns the
five callers of :mod:`tools` into LlamaIndex ``FunctionTool`` objects, so the
model can turn a question into ranked pages and a page into text it can quote.

It is the **only** module of the toolkit that knows about LlamaIndex.  The
library half - :mod:`settings` and :mod:`tools` - imports the two core modules
and nothing of the framework, so the web stays usable, and testable, on its
own: that is the contract ``core/web_browser/tests/test_seam.py`` holds the
reader to, and this package keeps the same boundary on the other side.

Importing this adapter
----------------------

The toolkit lives in a hyphenated directory (``toolkits/web-toolkit/``), which
is not a valid Python identifier, so it is reached through the alias that
``toolkits/__init__.py`` registers::

    from toolkits.web_toolkit.agent_web_toolkit import get_all_tools

The five tools
--------------

``web_search``
    Ranked pointers: a title, a URL and the words around the match.  Never the
    page itself.

``web_open_page``
    A page read: its title, its readable content as Markdown, and a numbered
    list of the links it carries.

``web_follow`` / ``web_back`` / ``web_close``
    The session - the page a number points at, the page before this one, and a
    fresh budget.

**Two switches, and off means off.**  ``web_search.enabled`` removes the
search and ``web_browser.enabled`` removes the other four.  With both false
the adapter returns an empty list, the **Web** category does not exist, the
retriever indexes nothing of it, and the agent behaves exactly as it did
before this toolkit existed - the same contract
``toolkits/project-rag-toolkit/`` keeps for ``TORVALDS_PROJECT_INDEX``.

**Why the web is on by default.**  The RAG and the MCP servers need something
built or written before they work; the web tools need nothing, and a
capability that works out of the box and is off by default is a capability the
operator never discovers.

Category: Web
Retriever Keywords: web, internet, search, browse, page, url, read, link, navigate
"""

from __future__ import annotations

import logging
from typing import List

from llama_index.core.tools import FunctionTool

# The library half is imported with a *relative* import: the only form that
# resolves both inside this repository (where the directory name carries a
# hyphen) and in a standalone installation of the package.
from .settings import WebToolkitSettings
from .tools import get_web_tools_settings, reset_settings
from .tools import web_back as _web_back
from .tools import web_close as _web_close
from .tools import web_follow as _web_follow
from .tools import web_open_page as _web_open_page
from .tools import web_search as _web_search

logger = logging.getLogger(__name__)

__all__ = [
    "get_all_tools",
    "get_web_tools",
    "logger",
    "reset_settings",
    "web_back",
    "web_close",
    "web_follow",
    "web_open_page",
    "web_search",
]

#: The description of each tool, which is the retriever's search index.
#:
#: The model finds a tool by the words in it, so each one names the **task**
#: and not the mechanism, and each carries the ``Category:`` tag the menu
#: reads.  The ``web_`` prefix keeps the retriever and the menu from confusing
#: these with the Git, the GitHub or the Shodan vocabulary.
DESCRIPTIONS = {
    "web_search": (
        "Search the web for pages matching a query. Returns ranked pointers: a title, "
        "a URL and the words around the match. Use it to find where something is "
        "written, then read it with web_open_page. Category: Web"
    ),
    "web_open_page": (
        "Fetch a web page and read it: its title, its readable content as Markdown, and "
        "a numbered list of its links. Use it to quote a page, or before web_follow. "
        "Category: Web"
    ),
    "web_follow": (
        "Follow a numbered link of the page that is open. The numbers belong to the "
        "page that is open; a number from a page you have left is refused. Category: Web"
    ),
    "web_back": (
        "Return to the previous page. Use it when a page was not the one you wanted: it "
        "costs nothing and does not fetch again. Category: Web"
    ),
    "web_close": (
        "Close the browsing session and start a new one. Use it when you are done with a "
        "thread of reading, to read again with a fresh budget. Category: Web"
    ),
}


def web_search(query: str, limit: int = 0, language: str = "") -> str:
    """Search the web for pages matching a query.

    Use it to find *where* something is written, before reading it: the answer
    is a ranked list of pointers - a title, a URL and the words around the
    match - and never the page itself.

    Args:
        query: The question, in your own words.
        limit: How many results to keep; ``0`` means the configured number.
        language: The language of the answer, as a code such as ``"de"``;
            empty means the configured one.

    Returns:
        A JSON envelope: the results, the engines that answered, and the ones
        that did not.

    Category: Web
    """
    return _web_search(query, limit=limit, language=language)


def web_open_page(url: str, max_chars: int = 0) -> str:
    """Fetch a web page and read it.

    The answer is the page's title, its readable content as Markdown, and a
    numbered list of the links it carries. A page that needs JavaScript cannot
    be read and is refused by name, not shown empty.

    Args:
        url: The absolute URL of the page, usually one a search returned.
        max_chars: The most characters to keep; ``0`` means the configured
            budget. The envelope says ``truncated`` when the text was cut.

    Returns:
        A JSON envelope: the page, or the refusal that names why not.

    Category: Web
    """
    return _web_open_page(url, max_chars=max_chars)


def web_follow(target_id: int) -> str:
    """Follow a numbered link of the page that is open.

    Args:
        target_id: The number of the target, as the open page numbered it.

    Returns:
        A JSON envelope: the page it points at, or the refusal that names why
        not.

    Category: Web
    """
    return _web_follow(target_id)


def web_back() -> str:
    """Return to the previous page.

    Returns:
        A JSON envelope: the page that was open before this one.

    Category: Web
    """
    return _web_back()


def web_close() -> str:
    """Close the browsing session and start a new one.

    Returns:
        A JSON envelope that says the budget is fresh.

    Category: Web
    """
    return _web_close()


def get_all_tools() -> List[FunctionTool]:
    """Return the tools of the web, for the retriever of the agent.

    The tools go to the **retriever** and not to the prompt: their schemas are
    paid on every request if they sit in the prompt, for a capability that most
    requests never touch.

    The list is built from the two switches of the configuration, and it is
    **empty** when both are off - which is what makes ``web_search.enabled =
    false`` remove the search, and both switches remove the Web category
    altogether.

    Returns:
        The enabled tools, in the order of the menu: the search, then the four
        of the reader.
    """
    settings: WebToolkitSettings = get_web_tools_settings()
    if not settings.enabled:
        logger.info(
            "the web is off: set web_search.enabled or web_browser.enabled to give "
            "the agent the web"
        )
        return []

    tools: List[FunctionTool] = []
    if settings.search_enabled:
        tools.append(
            FunctionTool.from_defaults(fn=web_search, description=DESCRIPTIONS["web_search"])
        )
    if settings.browse_enabled:
        tools.extend(
            [
                FunctionTool.from_defaults(
                    fn=web_open_page, description=DESCRIPTIONS["web_open_page"]
                ),
                FunctionTool.from_defaults(
                    fn=web_follow, description=DESCRIPTIONS["web_follow"]
                ),
                FunctionTool.from_defaults(
                    fn=web_back, description=DESCRIPTIONS["web_back"]
                ),
                FunctionTool.from_defaults(
                    fn=web_close, description=DESCRIPTIONS["web_close"]
                ),
            ]
        )
    return tools


#: The name the orchestrators call, which is the convention of every toolkit of
#: this repository.
def get_web_tools() -> List[FunctionTool]:
    """Return the tools of the web - the name the orchestrators import.

    Returns:
        The enabled tools, or an empty list when the web is off.
    """
    return get_all_tools()
