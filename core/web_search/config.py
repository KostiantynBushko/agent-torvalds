"""The settings of a search, and the engine that they build.

The file of the agent — ``~/.config/torvalds/config.toml`` — belongs to
the application, and not to this library.  ``components/config.py`` owns
the location of the file, the precedence of the four layers, the
provenance of every value and the template that teaches the operator
what may be written in there.  The core **reads no file**: it is handed
three values, it checks them, and it builds the engine.  That is what
lets an application keep its settings somewhere else entirely — a
command line, a database, a test — and still get the same engine.

The three values are the ones the ``[web_search]`` table of the file
carries, and they are the whole of the configuration of the search:

    [web_search]
    # The engines to ask, in the order their results are ranked.
    # Overrides: TORVALDS_WEB_SEARCH_PROVIDERS
    providers = "duckduckgo,wikipedia"

    # The base URL of a SearXNG instance, when there is one.
    # Overrides: TORVALDS_SEARXNG_URL
    searxng_url = ""

    # The language of Wikipedia, as a code such as "de".
    wikipedia_language = "en"

The defaults are the engines that need no key and no machine of the
operator: **DuckDuckGo first, Wikipedia second**.  A SearXNG instance is
asked only when its address is stated, because an address nobody stated
is a machine nobody chose.

**A list left to its default follows the address.**  When ``providers``
is not written in the file and an address is, the instance is added to
the list — the behaviour the module has had since it shipped, so that a
file written for the version before this one keeps working.  A list that
**is** written is taken as it stands, in its order, and then the address
has to be there when the list names ``searxng``.

**A value that cannot be used is refused, not repaired.**  A name of an
engine that does not exist, a list that is empty, an address that is not
one, a language that is not a code: each is a
:class:`WebSearchConfigError` that names the key of the file and the
value that has to change.  A typo in a setting of the search must not
turn into a silent search of a different engine.

Category: Core / Web Search
Retriever Keywords: search settings, configuration, providers, searxng,
                    wikipedia, config.toml, web search
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence, Tuple, Union

from .cache import ResultCache
from .engine import WebSearchEngine
from .providers.duckduckgo import DuckDuckGoProvider
from .providers.searxng import SearXNGProvider
from .providers.wikipedia import WikipediaProvider
from .transport import HttpTransport, UrllibTransport

__all__ = [
    "DEFAULT_LANGUAGE",
    "DEFAULT_PROVIDERS",
    "KEY_LANGUAGE",
    "KEY_PROVIDERS",
    "KEY_SEARXNG_URL",
    "KNOWN_PROVIDERS",
    "SEPARATOR",
    "WebSearchConfig",
    "WebSearchConfigError",
    "engine_from_config",
]

#: The engines asked when nothing is configured: the ones that need no
#: key, in the order their results are ranked.
DEFAULT_PROVIDERS: Tuple[str, ...] = ("duckduckgo", "wikipedia")

#: Every engine this module can build.  The order is the order of the
#: message an unknown name receives.
KNOWN_PROVIDERS: Tuple[str, ...] = ("duckduckgo", "searxng", "wikipedia")

#: The language of Wikipedia when nothing is configured.
DEFAULT_LANGUAGE = "en"

#: What separates two names in the file, which carries a string and not
#: an array - the same way ``skills.dirs`` carries its folders.
SEPARATOR = ","

#: The keys of the file this module reads, as the section spells them.
KEY_PROVIDERS = "web_search.providers"
KEY_SEARXNG_URL = "web_search.searxng_url"
KEY_LANGUAGE = "web_search.wikipedia_language"

#: The schemes an address of an instance may have.
_SCHEMES = ("http://", "https://")

#: A language of Wikipedia: ``de``, ``zh-yue``, ``simple``.
_LANGUAGE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class WebSearchConfigError(ValueError):
    """A setting of the search cannot be used, and the message says which.

    It is a :class:`ValueError` so that a caller which knows nothing of
    this module can still treat it as a value that was refused.
    """


@dataclass(frozen=True)
class WebSearchConfig:
    """The three settings of a search, checked.

    Attributes:
        providers: The engines to ask, in the order their results are
            ranked.
        searxng_url: The base URL of the instance of SearXNG, or the
            empty string when there is none.
        wikipedia_language: The language of the encyclopedia, as a code
            such as ``"de"``.
    """

    providers: Tuple[str, ...] = DEFAULT_PROVIDERS
    searxng_url: str = ""
    wikipedia_language: str = DEFAULT_LANGUAGE

    @classmethod
    def from_config(cls, config) -> "WebSearchConfig":
        """Read the three settings from a loader that answers ``get(key)``.

        The object is not imported: anything that answers ``get`` with the
        dotted key of the file will do - the configuration of the agent,
        a dictionary of a test, a loader of an application that keeps its
        settings somewhere else.

        Args:
            config: The loader.

        Returns:
            The checked settings.

        Raises:
            WebSearchConfigError: A value of the loader cannot be used.
        """
        return cls.from_values(
            providers=config.get(KEY_PROVIDERS),
            searxng_url=config.get(KEY_SEARXNG_URL),
            wikipedia_language=config.get(KEY_LANGUAGE),
        )

    @classmethod
    def from_values(
        cls,
        providers: Union[str, Sequence[str], None] = None,
        searxng_url: Optional[str] = None,
        wikipedia_language: Optional[str] = None,
    ) -> "WebSearchConfig":
        """Check what the file, the environment or a caller carries.

        Args:
            providers: The engines, as the string of the file
                (``"duckduckgo, wikipedia"``) or as a sequence of names.
                ``None`` asks for the default list, which follows the
                address: with an address the instance is added to it.
            searxng_url: The base URL of an instance, or ``None`` or the
                empty string when there is none.
            wikipedia_language: The language of Wikipedia.  ``None`` is
                the default.

        Returns:
            The configuration, in the order the engines are asked.

        Raises:
            WebSearchConfigError: A value cannot be used.  The message
                names the key of the file and what it may hold.
        """
        address = _address(searxng_url)
        resolved = _names(providers)
        if providers is None and address:
            resolved = resolved + ("searxng",)
        if "searxng" in resolved and not address:
            raise WebSearchConfigError(
                "web_search.providers asks an engine named searxng, so "
                "web_search.searxng_url has to carry the address of the "
                "instance - or TORVALDS_SEARXNG_URL, which overrides it"
            )
        return cls(
            providers=resolved,
            searxng_url=address,
            wikipedia_language=_language(wikipedia_language),
        )


def _names(value: Union[str, Sequence[str], None]) -> Tuple[str, ...]:
    """The names of the engines, lowercased and checked.

    Args:
        value: The string of the file, a sequence, or ``None``.

    Returns:
        The names, in the order they were given.

    Raises:
        WebSearchConfigError: The list is empty, names an engine that
            does not exist, or names one of them twice.
    """
    if value is None:
        return DEFAULT_PROVIDERS
    if isinstance(value, str) and not value.strip():
        # A setting left empty in the file is a setting not written: the
        # default list is the one the address still may add to.
        return DEFAULT_PROVIDERS
    if isinstance(value, str):
        parts: Sequence[Any] = value.split(SEPARATOR)
    elif isinstance(value, (list, tuple)):
        parts = value
    else:
        raise WebSearchConfigError(
            f"web_search.providers is {value!r}, which is neither a "
            f"string of names separated by '{SEPARATOR}' nor a list of them"
        )
    names = tuple(str(part).strip().lower() for part in parts if str(part).strip())
    if not names:
        raise WebSearchConfigError(
            "web_search.providers is empty: a search asks at least one "
            f"engine, and this module has {', '.join(KNOWN_PROVIDERS)}"
        )
    unknown = [name for name in names if name not in KNOWN_PROVIDERS]
    if unknown:
        raise WebSearchConfigError(
            f"web_search.providers names {', '.join(unknown)}, which this "
            f"module does not have; it has {', '.join(KNOWN_PROVIDERS)}"
        )
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise WebSearchConfigError(
            f"web_search.providers names {', '.join(repeated)} more than "
            "once, and one engine is asked once"
        )
    return names


def _address(value: Optional[str]) -> str:
    """The address of the instance, checked.

    Args:
        value: What the file, the environment or a caller carries.

    Returns:
        The address without its trailing slash, or the empty string when
        there is none.

    Raises:
        WebSearchConfigError: The value is not an address.
    """
    text = "" if value is None else str(value).strip().rstrip("/")
    if not text:
        return ""
    if not text.lower().startswith(_SCHEMES):
        raise WebSearchConfigError(
            f"web_search.searxng_url is {text!r}, which is not the address "
            "of an instance: it has to start with http:// or https://"
        )
    return text


def _language(value: Optional[str]) -> str:
    """The language of Wikipedia, checked.

    Args:
        value: What the file, the environment or a caller carries.

    Returns:
        The code, lowercased, or the default when there is none.

    Raises:
        WebSearchConfigError: The value is not a language code.
    """
    text = "" if value is None else str(value).strip().lower()
    if not text:
        return DEFAULT_LANGUAGE
    if not _LANGUAGE.match(text):
        raise WebSearchConfigError(
            f"web_search.wikipedia_language is {text!r}, which is not a "
            "language code such as 'de'"
        )
    return text


def engine_from_config(
    config: WebSearchConfig,
    transport: Optional[HttpTransport] = None,
    cache: Optional[ResultCache] = None,
    timeout: Optional[float] = None,
    clock=None,
    sleep=None,
) -> WebSearchEngine:
    """Build the engine the settings describe.

    The providers share one transport and one cache, so that a search of
    two engines is two requests and not two clients.

    Args:
        config: The checked settings.
        transport: The transport every provider shares.  One
            :class:`~core.web_search.transport.UrllibTransport` when it
            is ``None``.
        cache: The cache of the answers.  A
            :class:`~core.web_search.cache.ResultCache` when it is
            ``None``: the cache is on by default, because the second ask
            of a question is the case this module exists for.
        timeout: The time a request may take, in seconds.  The default
            of the transport when it is ``None``.
        clock: The function that reads the time.
        sleep: The function that waits.

    Returns:
        The engine, with the providers in the order the settings give.
    """
    shared = transport if transport is not None else UrllibTransport()
    builders = {
        "duckduckgo": lambda: DuckDuckGoProvider(
            transport=shared, timeout=timeout
        ),
        "wikipedia": lambda: WikipediaProvider(
            language=config.wikipedia_language, transport=shared, timeout=timeout
        ),
        "searxng": lambda: SearXNGProvider(
            endpoint=config.searxng_url, transport=shared, timeout=timeout
        ),
    }
    return WebSearchEngine(
        [builders[name]() for name in config.providers],
        cache=cache if cache is not None else ResultCache(),
        clock=clock,
        sleep=sleep,
    )
