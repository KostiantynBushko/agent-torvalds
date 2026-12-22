"""
The data of a search - the contract of the module.

Everything the module reports is a **frozen dataclass** of this module,
and they are the only types a caller has to know.

The rules the data keeps:

* **A rank is a position, not a score.**  ``rank`` is 1-based and says
  where the engine put the result.  ``score`` is ``None`` unless the
  provider that found the result gave a number - the module never
  invents one.
* **A result carries an absolute URL,** and it is the URL a reader
  follows: the absolute form, not the redirect wrapper of the engine
  that answered.
* **The text of a result is text.**  No markup and no entity survives
  :mod:`core.web_search.normalize`, so a caller that renders a title
  renders a title.
* **A response says what it could not do.**  The provider that failed
  is named in ``failed``, the reason is in ``warnings``, and
  ``truncated`` says that results were dropped to honour the limit.  A
  search that lost one engine is a search with fewer results, not a
  silent one.

The classes are ordered as a search fills them: the question, then one
result, then the answer.

Category: Core
Retriever Keywords: search, web, query, result, response, ranking
"""

from dataclasses import dataclass
from typing import Iterator, Optional, Tuple

#: The number of results a query asks for when it names none.
DEFAULT_LIMIT = 10

#: The largest number of results a query may ask for.
#:
#: The cap is the module's, not an engine's: a caller that asks for two
#: hundred results pays for two hundred results on the wire, and a
#: search that answers a question never needs them.  A provider clamps
#: the number it sends to its own API as well.
MAX_LIMIT = 50


@dataclass(frozen=True)
class SearchQuery:
    """What is asked of the engines.

    The text is **normalised on construction**: it is stripped, and a
    run of whitespace inside it becomes one space.  A query that is
    empty after that is a :class:`ValueError`, not a search that
    returns nothing - the two are different answers, and a caller must
    be able to tell them apart.

    The fields besides the text and the limit are **preferences**, and
    a provider that cannot honour one says so by answering without it,
    not by failing: ``language`` and ``region`` are codes the engine
    understands (``"de"``, ``"us-en"``), and a provider that has no use
    for them ignores them.
    """

    #: The words of the query - stripped, with runs of whitespace
    #: collapsed.  Never empty.
    text: str

    #: How many results the caller wants, between 1 and
    #: :data:`MAX_LIMIT`.
    limit: int = DEFAULT_LIMIT

    #: The language of the answer, as a code such as ``"de"``.
    language: Optional[str] = None

    #: The region of the answer, as a code such as ``"us-en"``.
    region: Optional[str] = None

    #: Whether the engine is asked to leave adult results out.  The
    #: default is on: a search that does not ask for them does not get
    #: them.
    safe_search: bool = True

    def __post_init__(self) -> None:
        """Normalise the text, and refuse a query that asks nothing."""
        if not isinstance(self.text, str):
            raise ValueError("the text of a query is a string")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int):
            raise ValueError("the limit of a query is an integer")
        if not 1 <= self.limit <= MAX_LIMIT:
            raise ValueError(
                f"the limit of a query is between 1 and {MAX_LIMIT}, "
                f"not {self.limit}"
            )
        text = " ".join(self.text.split())
        if not text:
            raise ValueError("the text of a query is never empty")
        object.__setattr__(self, "text", text)

    def with_limit(self, limit: int) -> "SearchQuery":
        """Return the same question, asking for another number of results.

        Args:
            limit: The number of results to ask for.

        Returns:
            A query of the same text and preferences, with the new
            limit.
        """
        return SearchQuery(
            text=self.text,
            limit=limit,
            language=self.language,
            region=self.region,
            safe_search=self.safe_search,
        )

    @property
    def cache_key(self) -> str:
        """The identity of this query for a cache.

        Every field that changes the answer is in it, and nothing else
        - a cache keyed by the text alone would answer a question about
        ten results with the answer to a question about five.

        Returns:
            A string that is equal for two queries that ask the same
            thing, and different otherwise.
        """
        return "|".join(
            (
                self.text.casefold(),
                str(self.limit),
                (self.language or "").casefold(),
                (self.region or "").casefold(),
                "safe" if self.safe_search else "open",
            )
        )


@dataclass(frozen=True)
class SearchResult:
    """One result, as the engine reports it.

    A result is a **pointer**: a title, a URL and the words around it.
    The module never fetches the page, never summarises it and never
    decides whether the page is good - that is the reader's work.  What
    the module decides is the position, and the position is ``rank``.
    """

    #: The position of the result in the answer, 1-based.
    rank: int

    #: The title of the page, as text.
    title: str

    #: The absolute URL of the page, without the redirect wrapper of
    #: the engine and without its tracking parameters.
    url: str

    #: The words the engine shows around the match, as text.  Empty
    #: when the engine gave none - the module never invents a summary.
    snippet: str

    #: The name of the provider that found the result.
    provider: str

    #: The score the provider gave the result, ``None`` when it gave
    #: none.  The scores of two providers are **not comparable**, which
    #: is why the engine orders by provider and not by this number.
    score: Optional[float] = None

    #: The publication date the engine reported, as the string it
    #: reported.  The module does not parse it: the formats differ from
    #: one engine to another, and a date that cannot be read is worse
    #: than a date that is the engine's own.
    published_at: Optional[str] = None

    def __post_init__(self) -> None:
        """Refuse a result that cannot be ranked or followed."""
        if self.rank < 1:
            raise ValueError(f"a rank is 1 or more, not {self.rank}")
        if not self.url:
            raise ValueError("a result carries a URL")


@dataclass(frozen=True)
class SearchResponse:
    """The answer of the engine - the results, and what it cost.

    A response is returned even when the engines found nothing: an
    empty ``results`` with a non-empty ``providers`` is the engine
    saying *nothing matched*, and that is an answer.  The one case that
    is not a response is the case where no engine answered at all, and
    that is a raised error instead.
    """

    #: The question that was asked - with the limit the engine applied.
    query: SearchQuery

    #: The results, ranked from 1.
    results: Tuple[SearchResult, ...] = ()

    #: The names of the providers that answered, in the order they were
    #: asked.  Empty only in a response built by hand.
    providers: Tuple[str, ...] = ()

    #: The names of the providers that failed, in the order they were
    #: asked.
    failed: Tuple[str, ...] = ()

    #: One line per failure, naming the provider and the reason.
    warnings: Tuple[str, ...] = ()

    #: How many results were dropped because another provider, or
    #: another result of the same provider, had already pointed at the
    #: same page.
    duplicates_removed: int = 0

    #: How long the answer took, in milliseconds.
    elapsed_ms: float = 0.0

    #: Whether this answer came out of the cache instead of the wire.
    cached: bool = False

    #: Whether results were dropped to honour the limit of the query.
    truncated: bool = False

    def __iter__(self) -> Iterator[SearchResult]:
        """Iterate over the results, so that a response reads as a list."""
        return iter(self.results)

    def __len__(self) -> int:
        """Report the number of results."""
        return len(self.results)

    @property
    def ok(self) -> bool:
        """Whether at least one engine answered.

        A search that lost one engine and kept another is ``ok``; a
        search that lost them all has already raised.
        """
        return bool(self.providers)
