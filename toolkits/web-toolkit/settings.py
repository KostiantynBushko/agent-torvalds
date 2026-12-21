"""The settings of the web toolkit - what the agent is told about the web.

This is the **agent-facing** half of the configuration.  The library modules
keep their own vocabulary and read nothing of the file: the search has
``web_search.*`` and reads it through
:meth:`core.web_search.WebSearchConfig.from_config`, and the reader has none
at all.  What is added here is the wiring: which of the two capabilities the
agent is given, and the three safety numbers the tool layer decides - the
character budget of a page, the page budget of a session, and the
same-origin pause on ``follow``.

| field | key | env | default |
|---|---|---|---|
| ``search_enabled`` | ``web_search.enabled`` | ``TORVALDS_WEB_SEARCH_ENABLED`` | ``true`` |
| ``search_default_limit`` | ``web_search.default_limit`` | ``TORVALDS_WEB_SEARCH_DEFAULT_LIMIT`` | ``10`` |
| ``brave_api_key`` | — | ``TORVALDS_BRAVE_API_KEY`` | ``""`` |
| ``browse_enabled`` | ``web_browser.enabled`` | ``TORVALDS_WEB_BROWSER_ENABLED`` | ``true`` |
| ``max_chars`` | ``web_browser.max_chars`` | ``TORVALDS_WEB_BROWSER_MAX_CHARS`` | ``8000`` |
| ``max_targets`` | ``web_browser.max_targets`` | ``TORVALDS_WEB_BROWSER_MAX_TARGETS`` | ``60`` |
| ``max_pages`` | ``web_browser.max_pages`` | ``TORVALDS_WEB_BROWSER_MAX_PAGES`` | ``10`` |
| ``max_depth`` | ``web_browser.max_depth`` | ``TORVALDS_WEB_BROWSER_MAX_DEPTH`` | ``2`` |
| ``cache_ttl`` | ``web_browser.cache_ttl`` | ``TORVALDS_WEB_BROWSER_CACHE_TTL`` | ``300`` |
| ``cache_entries`` | ``web_browser.cache_entries`` | ``TORVALDS_WEB_BROWSER_CACHE_ENTRIES`` | ``16`` |
| ``follow_same_origin`` | ``web_browser.follow_same_origin`` | ``TORVALDS_WEB_BROWSER_FOLLOW_SAME_ORIGIN`` | ``true`` |
| ``timeout`` | ``web_browser.timeout`` | ``TORVALDS_WEB_BROWSER_TIMEOUT`` | ``10`` |

**Why the web is on by default when the RAG and the MCP servers are off.**
Those two need something built or written before they work - an index of
thousands of embeddings, a file of servers.  The web tools need nothing:
DuckDuckGo, Bing and Wikipedia answer with no account and no key.  A capability
that works out of the box and is off by default is a capability the operator
never discovers.

**The 8,000 characters are not the reader's own budget.**
:data:`core.web_browser.parse.DEFAULT_MAX_CHARS` is ``40_000``, roughly ten
thousand tokens - more than the context window this project runs with, and
enough for one page to evict the conversation.  The tool layer reads a page
at :data:`DEFAULT_MAX_CHARS` (8,000) and says ``truncated`` when it cut.

The object is frozen, like every settings object of this project: a settings
object a caller can change halfway is a behaviour that cannot be reproduced.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from typing import Any, Optional

from core.web_search import KNOWN_PROVIDERS, WebSearchConfig

from .brave_provider import KEY_ENVIRONMENT_VARIABLE
from .brave_provider import PROVIDER_NAME

__all__ = [
    "DEFAULT_CACHE_ENTRIES",
    "DEFAULT_CACHE_TTL",
    "DEFAULT_FOLLOW_SAME_ORIGIN",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_PAGES",
    "DEFAULT_MAX_TARGETS",
    "DEFAULT_SEARCH_LIMIT",
    "DEFAULT_TIMEOUT",
    "BRAVE_KEY_ENVIRONMENT_VARIABLE",
    "KEY_BROWSE_ENABLED",
    "KEY_CACHE_ENTRIES",
    "KEY_CACHE_TTL",
    "KEY_FOLLOW_SAME_ORIGIN",
    "KEY_MAX_CHARS",
    "KEY_MAX_DEPTH",
    "KEY_MAX_PAGES",
    "KEY_MAX_TARGETS",
    "KEY_SEARCH_DEFAULT_LIMIT",
    "KEY_SEARCH_ENABLED",
    "KEY_TIMEOUT",
    "WebToolkitSettings",
]

#: Whether the agent is given ``web_search`` at all.
KEY_SEARCH_ENABLED = "web_search.enabled"

#: How many results the search keeps when the model does not say.
KEY_SEARCH_DEFAULT_LIMIT = "web_search.default_limit"

#: Whether the agent is given the reader at all.
KEY_BROWSE_ENABLED = "web_browser.enabled"

#: The most characters of Markdown kept per page.
KEY_MAX_CHARS = "web_browser.max_chars"

#: The most targets kept per page.
KEY_MAX_TARGETS = "web_browser.max_targets"

#: The most pages one session may read.
KEY_MAX_PAGES = "web_browser.max_pages"

#: How far ``follow`` may chain from an opened page.
KEY_MAX_DEPTH = "web_browser.max_depth"

#: How long a page stays servable from the session's cache, in seconds.
KEY_CACHE_TTL = "web_browser.cache_ttl"

#: How many pages the session's cache holds.
KEY_CACHE_ENTRIES = "web_browser.cache_entries"

#: Whether a numbered target that leaves the host may be followed by number.
KEY_FOLLOW_SAME_ORIGIN = "web_browser.follow_same_origin"

#: The time one request may take, in seconds.
KEY_TIMEOUT = "web_browser.timeout"

#: The most characters of Markdown one page view carries by default.
#:
#: Eight thousand and not the reader's forty thousand: a page is an excerpt,
#: it says so with ``truncated``, and the model may ask for more.
DEFAULT_MAX_CHARS = 8_000

#: The most targets one page view carries by default.
DEFAULT_MAX_TARGETS = 60

#: The most pages one session may read by default.
DEFAULT_MAX_PAGES = 10

#: How far ``follow`` may chain from an opened page by default.
DEFAULT_MAX_DEPTH = 2

#: How long a page stays servable from the cache by default, in seconds.
DEFAULT_CACHE_TTL = 300.0

#: How many pages the cache holds by default.
DEFAULT_CACHE_ENTRIES = 16

#: Whether a target that leaves the host must be named by its URL by default.
#:
#: It is a deliberate pause and not a security boundary: a model that has the
#: URL can always call ``web_open_page``.  The real controls are the egress
#: policy and the budget.
DEFAULT_FOLLOW_SAME_ORIGIN = True

#: The time one request may take by default, in seconds.
DEFAULT_TIMEOUT = 10.0

#: How many results a search keeps when the model does not say.
DEFAULT_SEARCH_LIMIT = 10

#: The environment variable that carries the key of Brave Search.
#:
#: It is not a row of ``config.toml``: every key of this project is read
#: from the environment, and the file is written by the template and printed
#: by the command that shows a setting.
BRAVE_KEY_ENVIRONMENT_VARIABLE = KEY_ENVIRONMENT_VARIABLE

#: The engines the search may name: the four of the core, which need no
#: key, and Brave, whose key is the environment's.
KNOWN_SEARCH_ENGINES = KNOWN_PROVIDERS + (PROVIDER_NAME,)


def _flag(value: Any, default: bool) -> bool:
    """Read a flag from a loader that may answer a flag, a number or a word.

    The configuration file coerces its booleans before they arrive, so the
    usual case is a ``bool``.  A plain mapping - the loader of a test, or a
    caller that keeps its settings somewhere else - may answer ``"true"``,
    ``"1"`` or nothing at all, and this is the one place that decides what
    those mean.

    Args:
        value: What the loader said.
        default: What to answer when it said nothing.

    Returns:
        The flag.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    return default


def _number(value: Any, default: float) -> float:
    """Read a number, falling back rather than raising at the boot of an agent.

    A settings object that raises because one key of a hand-written file is
    wrong is a settings object that keeps the whole agent from starting over
    a page budget.

    Args:
        value: What the loader said.
        default: What to answer when it said nothing usable.

    Returns:
        The number.
    """
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class WebToolkitSettings:
    """What the agent is told about the web, in one immutable object.

    Attributes:
        search_enabled: Whether ``web_search`` is given to the agent.
        browse_enabled: Whether the reader and its four tools are given.
        search_default_limit: How many results the search keeps when the
            model does not say.
        max_chars: The most characters of Markdown kept per page.
        max_targets: The most targets kept per page.
        max_pages: The most pages one session may read.
        max_depth: How far ``follow`` may chain from an opened page.
        cache_ttl: How long a page stays servable from the cache, in seconds.
        cache_entries: How many pages the cache holds.
        follow_same_origin: Whether a numbered target that leaves the host
            must be named by its URL instead of followed by its number.
        timeout: The time one request may take, in seconds.
        search: The settings of :mod:`core.web_search` - the providers, the
            language and the address of the operator's SearXNG instance.
        brave_api_key: The key of the Brave Search plan, or the empty
            string.  Empty, Brave is not asked even when the providers
            name it: the search reports the missing key as the failure of
            that one engine, and the others still answer.
    """

    search_enabled: bool = True
    browse_enabled: bool = True
    search_default_limit: int = DEFAULT_SEARCH_LIMIT
    max_chars: int = DEFAULT_MAX_CHARS
    max_targets: int = DEFAULT_MAX_TARGETS
    max_pages: int = DEFAULT_MAX_PAGES
    max_depth: int = DEFAULT_MAX_DEPTH
    cache_ttl: float = DEFAULT_CACHE_TTL
    cache_entries: int = DEFAULT_CACHE_ENTRIES
    follow_same_origin: bool = DEFAULT_FOLLOW_SAME_ORIGIN
    timeout: float = DEFAULT_TIMEOUT
    search: WebSearchConfig = field(default_factory=WebSearchConfig)
    brave_api_key: str = ""

    def __post_init__(self) -> None:
        """Clamp the numbers into the range the reader and the session accept.

        Raises:
            ValueError: The search settings are not the search's.
        """
        if not isinstance(self.search, WebSearchConfig):
            raise ValueError(
                f"search must be a WebSearchConfig, not "
                f"{type(self.search).__name__}"
            )
        object.__setattr__(
            self, "search_default_limit", max(1, int(self.search_default_limit))
        )
        object.__setattr__(self, "max_chars", max(1, int(self.max_chars)))
        object.__setattr__(self, "max_targets", max(1, int(self.max_targets)))
        object.__setattr__(self, "max_pages", max(1, int(self.max_pages)))
        object.__setattr__(self, "max_depth", max(0, int(self.max_depth)))
        object.__setattr__(self, "cache_entries", max(1, int(self.cache_entries)))
        object.__setattr__(self, "cache_ttl", max(0.0, float(self.cache_ttl)))
        object.__setattr__(self, "timeout", max(0.1, float(self.timeout)))
        object.__setattr__(
            self, "brave_api_key", str(self.brave_api_key or "").strip()
        )

    @property
    def enabled(self) -> bool:
        """Whether either half of the web is given to the agent."""
        return self.search_enabled or self.browse_enabled

    @classmethod
    def from_config(cls, config: Optional[Any] = None) -> "WebToolkitSettings":
        """Read the settings from the loader of the application.

        The loader is anything that answers ``get`` with the dotted key of the
        configuration file - which is :data:`components.config.config` when
        the caller has none, and a mapping in the tests.  The application is
        imported **here** and not at the top of the module, so that the
        library half of this toolkit stays importable, and testable, on its
        own.

        Args:
            config: The loader.  The configuration of the running agent when
                it is ``None``.

        Returns:
            The settings.
        """
        loader = config if config is not None else _application_config()
        return cls(
            search_enabled=_flag(loader.get(KEY_SEARCH_ENABLED), True),
            browse_enabled=_flag(loader.get(KEY_BROWSE_ENABLED), True),
            search_default_limit=int(
                _number(loader.get(KEY_SEARCH_DEFAULT_LIMIT), DEFAULT_SEARCH_LIMIT)
            ),
            max_chars=int(_number(loader.get(KEY_MAX_CHARS), DEFAULT_MAX_CHARS)),
            max_targets=int(_number(loader.get(KEY_MAX_TARGETS), DEFAULT_MAX_TARGETS)),
            max_pages=int(_number(loader.get(KEY_MAX_PAGES), DEFAULT_MAX_PAGES)),
            max_depth=int(_number(loader.get(KEY_MAX_DEPTH), DEFAULT_MAX_DEPTH)),
            cache_ttl=_number(loader.get(KEY_CACHE_TTL), DEFAULT_CACHE_TTL),
            cache_entries=int(
                _number(loader.get(KEY_CACHE_ENTRIES), DEFAULT_CACHE_ENTRIES)
            ),
            follow_same_origin=_flag(
                loader.get(KEY_FOLLOW_SAME_ORIGIN), DEFAULT_FOLLOW_SAME_ORIGIN
            ),
            timeout=_number(loader.get(KEY_TIMEOUT), DEFAULT_TIMEOUT),
            search=WebSearchConfig.from_config(
                loader, known=KNOWN_SEARCH_ENGINES
            ),
            brave_api_key=_brave_key(),
        )

    def at(self, **changes: Any) -> "WebToolkitSettings":
        """Return these settings with some of them replaced.

        Args:
            **changes: The fields to replace.

        Returns:
            The new settings.
        """
        return replace(self, **changes)


def _brave_key() -> str:
    """Read the key of Brave Search from the environment.

    The key is not read through the loader, because it is not a setting of
    the file: it is a secret, and this project keeps its keys in the
    environment - so that the template of the file and the command that
    shows a setting cannot print it.

    Returns:
        The key, or the empty string when the environment carries none.
    """
    return os.environ.get(BRAVE_KEY_ENVIRONMENT_VARIABLE, "").strip()


def _application_config():
    """Return the configuration of the running agent.

    Returns:
        The loader of :mod:`components.config`, or a mapping that answers
        nothing when the application is not installed - a standalone use of
        this toolkit is not an error.
    """
    try:
        from components.config import config
    except ImportError:  # pragma: no cover - a standalone installation
        return {}
    return config
