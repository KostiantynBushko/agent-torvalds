"""
The tests of the cache - the answers that are still worth having.

The rules under test: an answer is served until it goes stale, a stale
answer is dropped and not served, a full cache drops the entry used
longest ago, and a cache that keeps nothing asks every time.
"""

from ..cache import ResultCache
from ..model import SearchQuery, SearchResponse
from .fixtures import Clock


def an_answer(text: str = "a question") -> SearchResponse:
    """Build an answer.

    Args:
        text: The text of the question.

    Returns:
        The answer.
    """
    return SearchResponse(
        query=SearchQuery(text=text), providers=("stub",), elapsed_ms=1.0
    )


def test_an_answer_that_was_stored_is_served():
    """The second ask of a question costs nothing."""
    cache = ResultCache(clock=Clock())
    answer = an_answer()

    cache.put("key", answer)

    assert cache.get("key") is answer
    assert cache.hits == 1
    assert cache.misses == 0


def test_a_question_that_was_never_asked_is_a_miss():
    """An empty cache answers nothing, and says so."""
    cache = ResultCache(clock=Clock())

    assert cache.get("key") is None
    assert cache.misses == 1


def test_an_answer_that_went_stale_is_not_served():
    """An answer older than the time to live is dropped."""
    clock = Clock()
    cache = ResultCache(ttl=10.0, clock=clock)
    cache.put("key", an_answer())

    clock.advance(10.5)

    assert cache.get("key") is None
    assert len(cache) == 0
    assert cache.misses == 1


def test_an_answer_inside_its_time_to_live_is_served():
    """The boundary of the time to live is the time to live."""
    clock = Clock()
    cache = ResultCache(ttl=10.0, clock=clock)
    cache.put("key", an_answer())

    clock.advance(9.5)

    assert cache.get("key") is not None


def test_a_cache_that_keeps_nothing_asks_every_time():
    """A time to live of zero turns the cache off."""
    clock = Clock()
    cache = ResultCache(ttl=0.0, clock=clock)

    cache.put("key", an_answer())

    assert cache.get("key") is None
    assert len(cache) == 0


def test_a_full_cache_drops_the_entry_used_longest_ago():
    """The question asked least recently is the one asked least again."""
    clock = Clock()
    cache = ResultCache(max_entries=2, clock=clock)
    cache.put("first", an_answer("first"))
    cache.put("second", an_answer("second"))

    # "first" is used, so "second" becomes the oldest.
    cache.get("first")
    cache.put("third", an_answer("third"))

    assert cache.get("first") is not None
    assert cache.get("second") is None
    assert cache.get("third") is not None


def test_clearing_the_cache_forgets_every_answer():
    """The cache can be emptied."""
    cache = ResultCache(clock=Clock())
    cache.put("key", an_answer())

    cache.clear()

    assert len(cache) == 0
    assert cache.get("key") is None
