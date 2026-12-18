"""
An instance of the operator's own - SearXNG.

SearXNG is a metasearch engine: an instance is configured with the
engines its operator trusts, and it answers with the merged results of
them in JSON.  The provider therefore needs **one** thing to work - the
base URL of an instance - and it has no default for it: the address of
an instance is the operator's, and a guess would send the queries of
the agent to a machine nobody chose.

An instance answers ``format=json`` only when its own settings allow
it; that is a server-side decision, documented in ``README.md`` of the
module, and this provider reports the refusal as the failure it is
rather than as a search that found nothing.

Category: Core
Retriever Keywords: search, searxng, metasearch, json, instance
"""

import json
import logging
from typing import List, Sequence

from ..model import SearchQuery
from ..provider import ProviderError, RawResult
from ..transport import TransportError, UrllibTransport

logger = logging.getLogger(__name__)

#: The environment variable that carries the instance, read by
#: :func:`core.web_search.default_engine`.
ENDPOINT_ENVIRONMENT_VARIABLE = "TORVALDS_SEARXNG_URL"


class SearXNGProvider:
    """The engines of one SearXNG instance, read through its JSON API."""

    #: The name the provider reports itself under.
    name = "searxng"

    def __init__(
        self,
        endpoint: str = None,
        transport=None,
        timeout: float = None,
    ) -> None:
        """Build the provider.

        Args:
            endpoint: The base URL of the instance, such as
                ``"http://127.0.0.1:8080"``.  A provider built without
                one fails when it is asked, and names the variable that
                carries it - it does not refuse to exist, because a
                list of providers is assembled before the search runs.
            transport: The transport that reads the API.
            timeout: The time a request may take, in seconds.
        """
        self._transport = (
            transport if transport is not None else UrllibTransport()
        )
        self._endpoint = (endpoint or "").strip().rstrip("/")
        self._timeout = timeout

    @property
    def endpoint(self) -> str:
        """The base URL of the instance, empty when there is none."""
        return self._endpoint

    def search(self, query: SearchQuery) -> Sequence[RawResult]:
        """Search the instance.

        Args:
            query: The question.  ``safe_search`` is passed as the
                strictness of the filter, and ``language`` as the
                language of the answer.

        Returns:
            The results the instance merged.

        Raises:
            ProviderError: No instance is configured, the API could not
                be read, or its answer was not JSON.
        """
        if not self._endpoint:
            raise ProviderError(
                self.name,
                "no instance is configured - set "
                f"{ENDPOINT_ENVIRONMENT_VARIABLE}",
            )
        params = {
            "q": query.text,
            "format": "json",
            "safesearch": "2" if query.safe_search else "0",
        }
        if query.language:
            params["language"] = query.language
        try:
            response = self._transport.get(
                f"{self._endpoint}/search",
                params=params,
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            )
        except TransportError as error:
            raise ProviderError(self.name, str(error)) from error
        if not response.ok:
            raise ProviderError(
                self.name, f"the instance answered with HTTP {response.status}"
            )
        try:
            payload = json.loads(response.body)
        except ValueError as error:
            raise ProviderError(
                self.name,
                "the answer is not JSON - the instance may refuse "
                f"the JSON format: {error}",
            ) from error
        results = self._results_of(payload)
        logger.debug(
            "%s: %d results for %r", self.name, len(results), query.text
        )
        return results

    def _results_of(self, payload: object) -> List[RawResult]:
        """Read the results out of the answer of the instance.

        Args:
            payload: The parsed answer.

        Returns:
            The results.  An entry without a URL is left out: a result
            that cannot be followed is not a result.
        """
        if not isinstance(payload, dict):
            return []
        entries = payload.get("results") or []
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
                    snippet=str(entry.get("content") or "").strip(),
                    score=_score_of(entry.get("score")),
                    published_at=entry.get("publishedDate") or None,
                )
            )
        return results


def _score_of(value: object) -> float:
    """Read the score of a result.

    Args:
        value: The field as the instance wrote it.

    Returns:
        The score, or ``None`` when the instance gave none - a number
        that cannot be read is not a zero.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
