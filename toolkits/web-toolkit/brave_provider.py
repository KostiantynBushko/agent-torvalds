"""
Brave Search - the one engine of this toolkit that needs a key.

Brave is an index of its own, searched over an HTTP API, and it is the
engine this project asks when an operator brings a key.  It is **not** in
:mod:`core.web_search.providers`, and the reason is the rule that module
states: its three engines need no account and no key, and a keyed engine
belongs where its key is.  The key of this project is the environment
variable ``TORVALDS_BRAVE_API_KEY``, and never a row of ``config.toml``:
the file is written by the template and printed by the command that
shows a setting, and a secret that is printed is a secret in a log.  So
the engine lives here, next to the only place that reads its key.

The class is a provider and nothing more: it carries ``name`` and
``search``, which is the whole of
:class:`core.web_search.provider.SearchProvider`, and it is handed to
:func:`core.web_search.engine_from_config` as a *builder*, so the search
shares one transport and one cache with the engines of the core.

**The key is the cost.**  A query of Brave spends the quota of a plan, and
a plan is a bill; nothing here retries a refused key, and an engine that
is named without a key fails when it is asked - with a sentence naming the
variable - rather than at the boot of the agent.  That is the same rule the
SearXNG provider follows for its address: a provider of a list is built
before the search runs, and a search of three engines is not lost because
the fourth has no key.

**What it answers is a pointer.**  Brave returns a title, a URL, a
description and the age of the page - not its text.  The text is the
business of :mod:`core.web_browser`, which is what makes a search cheap
enough to run without asking the operator first.

Category: Toolkit
Retriever Keywords: brave, search, provider, api key, web search, engine
"""

from __future__ import annotations

import json
import logging
from typing import Callable, Dict, List, Optional, Sequence

from core.web_search.model import SearchQuery
from core.web_search.provider import ProviderError, RawResult
from core.web_search.transport import HttpTransport, TransportError, UrllibTransport

logger = logging.getLogger(__name__)

#: The name the provider reports itself under, and the name the settings of
#: the search use for it.
PROVIDER_NAME = "brave"

#: The endpoint of the web search of Brave.
ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

#: The environment variable that carries the key.  There is no setting of
#: the file for it, on purpose - see the module docstring.
KEY_ENVIRONMENT_VARIABLE = "TORVALDS_BRAVE_API_KEY"

#: The header the key travels in.
KEY_HEADER = "X-Subscription-Token"

#: The most results one request may ask Brave for.  A query of the agent
#: may ask for more; the provider passes this ceiling to the API and
#: returns what the API gives, which is the rule of the seam.
MAX_COUNT = 20


class BraveProvider:
    """The web search of Brave, read through its JSON API."""

    #: The name the provider reports itself under.
    name = PROVIDER_NAME

    def __init__(
        self,
        api_key: str = "",
        transport: Optional[HttpTransport] = None,
        timeout: Optional[float] = None,
    ) -> None:
        """Build the provider.

        Args:
            api_key: The key of the operator's plan.  A provider built
                without one fails when it is asked, and names the setting
                - it does not refuse to exist, because a list of providers
                is assembled before the search runs.
            transport: The transport that reads the API.
            timeout: The time a request may take, in seconds.
        """
        self._transport = (
            transport if transport is not None else UrllibTransport()
        )
        self._api_key = (api_key or "").strip()
        self._timeout = timeout

    @property
    def has_key(self) -> bool:
        """Whether the provider was given a key."""
        return bool(self._api_key)

    def search(self, query: SearchQuery) -> Sequence[RawResult]:
        """Search the index of Brave.

        Args:
            query: The question.  ``limit`` is passed as the count, up to
                the ceiling of the API, ``safe_search`` as the strictness
                of the filter and ``language`` as the language of the
                results.

        Returns:
            The results Brave gave, in the order it gave them.

        Raises:
            ProviderError: No key is configured, the key was refused, the
                quota is spent, the API could not be reached, or its
                answer was not JSON.
        """
        if not self._api_key:
            raise ProviderError(
                self.name,
                f"no key is configured - set {KEY_ENVIRONMENT_VARIABLE} "
                "in the environment of the agent, or leave the engine "
                "out of web_search.providers",
            )
        params = {
            "q": query.text,
            "count": str(max(1, min(int(query.limit or 1), MAX_COUNT))),
            "safesearch": "strict" if query.safe_search else "off",
            # The bold markers of the answer are not read by anything here,
            # and the snippet is cleaner without them.
            "text_decorations": "false",
        }
        if query.language:
            params["search_lang"] = query.language
        try:
            response = self._transport.get(
                ENDPOINT,
                params=params,
                headers={
                    "Accept": "application/json",
                    KEY_HEADER: self._api_key,
                },
                timeout=self._timeout,
            )
        except TransportError as error:
            raise ProviderError(self.name, str(error)) from error
        if not response.ok:
            raise ProviderError(self.name, _refusal(response.status))
        try:
            payload = json.loads(response.body)
        except ValueError as error:
            raise ProviderError(
                self.name,
                f"the answer is not JSON, though HTTP {response.status} "
                f"said it was an answer: {error}",
            ) from error
        results = self._results_of(payload)
        logger.debug(
            "%s: %d results for %r", self.name, len(results), query.text
        )
        return results

    def _results_of(self, payload: object) -> List[RawResult]:
        """Read the results out of the answer of Brave.

        Args:
            payload: The parsed answer.

        Returns:
            The results.  An entry without a URL is left out: a result
            that cannot be followed is not a result.
        """
        if not isinstance(payload, dict):
            return []
        block = payload.get("web")
        if not isinstance(block, dict):
            return []
        entries = block.get("results") or []
        if not isinstance(entries, list):
            return []
        results: List[RawResult] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url") or "").strip()
            if not url:
                continue
            results.append(
                RawResult(
                    title=str(entry.get("title") or "").strip(),
                    url=url,
                    snippet=str(entry.get("description") or "").strip(),
                    # Brave reports no relevance number: a score the engine
                    # did not give is not a score.
                    score=None,
                    published_at=entry.get("page_age") or None,
                )
            )
        return results


def builder(
    api_key: str, timeout: Optional[float] = None
) -> Callable[[HttpTransport], BraveProvider]:
    """Build the builder of :func:`core.web_search.engine_from_config`.

    Args:
        api_key: The key of the operator's plan, or the empty string.
        timeout: The time a request may take, in seconds.

    Returns:
        A function of the transport the engine shares, which builds the
        provider - the shape the ``builders`` of the engine expects.
    """

    def build(transport: HttpTransport) -> BraveProvider:
        """Build the provider over the shared transport.

        Args:
            transport: The transport every provider of the engine shares.

        Returns:
            The provider.
        """
        return BraveProvider(api_key=api_key, transport=transport, timeout=timeout)

    return build


def engine_builders(
    api_key: str, timeout: Optional[float] = None
) -> Dict[str, Callable[[HttpTransport], BraveProvider]]:
    """The engines of this toolkit, as the call of the engine takes them.

    Args:
        api_key: The key of the operator's plan, or the empty string.
        timeout: The time a request may take, in seconds.

    Returns:
        ``{"brave": <builder>}`` - the mapping that
        :func:`core.web_search.engine_from_config` is given beside the
        settings it was checked against.
    """
    return {PROVIDER_NAME: builder(api_key, timeout=timeout)}


def _refusal(status: int) -> str:
    """Say what a status of Brave means, in the words of the operator.

    Args:
        status: The HTTP status of the answer.

    Returns:
        The sentence the warning of the response carries.
    """
    if status in (401, 403):
        return (
            f"the key was refused (HTTP {status}) - check "
            f"{KEY_ENVIRONMENT_VARIABLE}"
        )
    if status == 429:
        return (
            f"the rate limit of the plan is reached (HTTP {status}) - the "
            "quota of the key is spent for now"
        )
    if status == 422:
        return f"the query was refused (HTTP {status}) - Brave did not accept it"
    return f"Brave answered with HTTP {status}"
