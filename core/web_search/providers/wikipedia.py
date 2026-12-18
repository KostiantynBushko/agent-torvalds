"""
An encyclopedia, with an API - Wikipedia.

This provider is the counterweight to the others: it reads a
**documented API** that returns JSON, so it is the one engine of the
module whose answer is not a page to be parsed.  It is also narrow on
purpose - it answers about one language of one site, and it says so in
its name and in the article URLs it builds.

What the provider does **not** do: it does not rank by the snippet, it
does not follow redirects of the encyclopedia, and it does not decide
that an empty answer is a failure.  A query that matches no article
matches no article.

Category: Core
Retriever Keywords: search, wikipedia, api, encyclopedia, json
"""

import json
import logging
import urllib.parse
from typing import List, Sequence

from ..model import SearchQuery
from ..normalize import strip_tags
from ..provider import ProviderError, RawResult
from ..transport import TransportError, UrllibTransport

logger = logging.getLogger(__name__)

#: The language of the encyclopedia when the provider is not told
#: another one.
DEFAULT_LANGUAGE = "en"


class WikipediaProvider:
    """One language of Wikipedia, read through the MediaWiki API."""

    #: The name the provider reports itself under.
    name = "wikipedia"

    def __init__(
        self,
        transport=None,
        language: str = DEFAULT_LANGUAGE,
        endpoint: str = None,
        timeout: float = None,
    ) -> None:
        """Build the provider.

        Args:
            transport: The transport that reads the API.  A
                :class:`~core.web_search.transport.UrllibTransport` when
                it is ``None``.
            language: The language of the encyclopedia, as a code such
                as ``"de"``.
            endpoint: The API to read.  The endpoint of ``language``
                when it is ``None``.
            timeout: The time a request may take, in seconds.
        """
        self._transport = (
            transport if transport is not None else UrllibTransport()
        )
        self._language = (language or DEFAULT_LANGUAGE).strip().lower()
        self._endpoint = endpoint or (
            f"https://{self._language}.wikipedia.org/w/api.php"
        )
        self._article_base = f"https://{self._language}.wikipedia.org/wiki/"
        self._timeout = timeout

    def search(self, query: SearchQuery) -> Sequence[RawResult]:
        """Search the encyclopedia.

        Args:
            query: The question.  ``language`` is ignored: the language
                is the one the provider was built with, because the
                endpoint of one language does not search another.

        Returns:
            The articles the encyclopedia matched, in its own order.

        Raises:
            ProviderError: The API could not be read, or its answer was
                not the JSON it documents.
        """
        params = {
            "action": "query",
            "list": "search",
            "srsearch": query.text,
            "srlimit": str(query.limit),
            "srprop": "snippet|timestamp",
            "format": "json",
            "utf8": "1",
        }
        try:
            response = self._transport.get(
                self._endpoint,
                params=params,
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            )
        except TransportError as error:
            raise ProviderError(self.name, str(error)) from error
        if not response.ok:
            raise ProviderError(
                self.name, f"the API answered with HTTP {response.status}"
            )
        try:
            payload = json.loads(response.body)
        except ValueError as error:
            raise ProviderError(
                self.name, f"the answer is not JSON: {error}"
            ) from error
        results = self._results_of(payload)
        logger.debug(
            "%s: %d results for %r", self.name, len(results), query.text
        )
        return results

    def _results_of(self, payload: object) -> List[RawResult]:
        """Read the articles out of the answer of the API.

        Args:
            payload: The parsed answer.

        Returns:
            The articles.  An entry without a title is left out: an
            article that cannot be named cannot be linked to.
        """
        if not isinstance(payload, dict):
            return []
        query = payload.get("query") or {}
        if not isinstance(query, dict):
            return []
        entries = query.get("search") or []
        results: List[RawResult] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "").strip()
            if not title:
                continue
            results.append(
                RawResult(
                    title=title,
                    url=self._article_url(title),
                    snippet=strip_tags(str(entry.get("snippet") or "")),
                    published_at=entry.get("timestamp") or None,
                )
            )
        return results

    def _article_url(self, title: str) -> str:
        """Build the URL of an article from its title.

        Args:
            title: The title of the article, with spaces in it.

        Returns:
            The absolute URL of the article.
        """
        path = urllib.parse.quote(title.replace(" ", "_"), safe="/:")
        return f"{self._article_base}{path}"
