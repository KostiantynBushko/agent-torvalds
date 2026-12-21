"""
The tests of the session - the state a reader needs and a page does not have.

A session is state, and state is where the bugs live, so the suite is
organised by the four things the state can get wrong: what a page costs (the
budgets), which page a number refers to (the numbering), where the history
goes (the stack), and what survives a close.

No test here opens a socket, resolves a name or waits.  The fetcher answers
from a table, the pages are saved HTML, and the clock is the test's own - the
same rules the rest of this package is held to.
"""

import pytest

from ..model import BrowserError, BudgetExhausted, HttpError, StaleTarget
from ..parse import DEFAULT_MAX_CHARS
from ..session import (
    DEFAULT_CACHE_TTL,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    BrowserSession,
    PageVisit,
    session_summary,
)
from .fixtures import ARTICLE_HTML, PLAIN_HTML, page_of


class FakeFetcher:
    """A fetcher that answers from a table and records what it was asked.

    It implements :class:`~core.web_browser.fetch.Fetcher` and nothing else:
    it connects to nothing, which is what lets the session be tested without
    a wire.
    """

    def __init__(self, pages=None, error=None) -> None:
        """Build the fetcher.

        Args:
            pages: The body of each URL.
            error: The failure to raise instead of answering.
        """
        self.pages = dict(pages or {})
        self.error = error
        self.asked = []

    def fetch(self, url: str):
        """Answer one URL from the table.

        Args:
            url: The URL asked for.

        Returns:
            The page.

        Raises:
            HttpError: The URL is not in the table.
        """
        self.asked.append(url)
        if self.error is not None:
            raise self.error
        body = self.pages.get(url)
        if body is None:
            raise HttpError(f"the page {url} is not in the table", status=404, url=url)
        return page_of(body=body, final_url=url)


class Clock:
    """A clock the test moves by hand, so that the cache is aged without waiting."""

    def __init__(self, now: float = 1000.0) -> None:
        """Start the clock.

        Args:
            now: The first reading, in seconds.
        """
        self.now = now

    def __call__(self) -> float:
        """Return the reading.

        Returns:
            The time, in seconds.
        """
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the clock forward.

        Args:
            seconds: How far.
        """
        self.now += seconds


def _page_with_links(*hrefs: str) -> bytes:
    """Build a page whose content is one paragraph and the links given.

    Args:
        hrefs: The addresses the page links to.

    Returns:
        The HTML, as bytes.
    """
    anchors = "".join(f'<a href="{href}">{href}</a> ' for href in hrefs)
    return (
        "<html><head><title>A page of links</title></head><body><article>"
        "<p>Prose that is long enough to be read as the content of the page "
        "rather than as the furniture around it, which is what the extractor "
        "decides when it decides what the page is about.</p>"
        f"{anchors}</article></body></html>"
    ).encode("utf-8")


def _chain() -> dict:
    """Build four pages, each linking to the next.

    Returns:
        The table a :class:`FakeFetcher` answers from.
    """
    return {
        "https://a.example.org/": _page_with_links("https://b.example.org/"),
        "https://b.example.org/": _page_with_links("https://c.example.org/"),
        "https://c.example.org/": _page_with_links("https://d.example.org/"),
        "https://d.example.org/": PLAIN_HTML,
    }


def _id_of(view, suffix: str) -> int:
    """Return the id of the target whose address ends with *suffix*.

    The numbering is the page's, not the test's: asking the view for the id
    is what keeps a test about the protocol from breaking when the protocol
    numbers something differently.

    Args:
        view: The page.
        suffix: The end of the address wanted.

    Returns:
        The id of the target.
    """
    for target in view.targets:
        if target.url and target.url.endswith(suffix):
            return target.id
    raise AssertionError(f"no target of the page ends with {suffix!r}")


class TestTheReading:
    """One page in, one view out - and the second read is the first one."""

    def test_open_reads_the_page_and_returns_its_view(self):
        session = BrowserSession(FakeFetcher({"https://example.com/notes": ARTICLE_HTML}))
        view = session.open("https://example.com/notes")
        assert view.title == "Notes on Reading"
        assert "A page is not its markup" in view.text
        assert view.targets

    def test_the_session_asks_its_fetcher_once_per_page(self):
        fetcher = FakeFetcher({"https://example.com/notes": ARTICLE_HTML})
        session = BrowserSession(fetcher)
        session.open("https://example.com/notes")
        session.open("https://example.com/notes")
        assert fetcher.asked == ["https://example.com/notes"]

    def test_a_page_still_in_the_cache_is_not_fetched_again(self):
        clock = Clock()
        fetcher = FakeFetcher({"https://example.com/notes": ARTICLE_HTML})
        session = BrowserSession(fetcher, clock=clock)
        first = session.open("https://example.com/notes")
        clock.advance(DEFAULT_CACHE_TTL - 1)
        second = session.open("https://example.com/notes")
        assert first is second
        assert len(fetcher.asked) == 1

    def test_a_page_older_than_the_ttl_is_fetched_again(self):
        clock = Clock()
        fetcher = FakeFetcher({"https://example.com/notes": ARTICLE_HTML})
        session = BrowserSession(fetcher, clock=clock)
        session.open("https://example.com/notes")
        clock.advance(DEFAULT_CACHE_TTL + 1)
        session.open("https://example.com/notes")
        assert fetcher.asked == ["https://example.com/notes"] * 2
        assert session.pages_read == 2

    def test_two_spellings_of_one_page_are_one_page(self):
        """The visited set is keyed the way the search module keys it."""
        fetcher = FakeFetcher({"https://example.com/notes": ARTICLE_HTML})
        session = BrowserSession(fetcher)
        session.open("https://example.com/notes")
        session.open("https://example.com/notes?utm_source=feed")
        assert session.pages_read == 1

    def test_the_session_reads_a_page_with_the_budget_it_was_given(self):
        session = BrowserSession(
            FakeFetcher({"https://example.com/notes": ARTICLE_HTML}),
            max_chars=120,
        )
        view = session.open("https://example.com/notes")
        assert len(view.text) <= 120
        assert view.truncated is True
        assert session.max_chars == 120

    def test_a_second_budget_for_the_same_page_is_a_second_reading(self):
        """The cache holds one budget per address, and never mis-serves it."""
        fetcher = FakeFetcher({"https://example.com/notes": ARTICLE_HTML})
        session = BrowserSession(fetcher, max_chars=120)
        small = session.open("https://example.com/notes")
        wide = session.open("https://example.com/notes", max_chars=20_000)
        assert small is not wide
        assert len(wide.text) > len(small.text)
        assert session.pages_read == 2
        assert len(fetcher.asked) == 2

    def test_the_budget_of_the_session_is_the_one_the_cache_serves(self):
        fetcher = FakeFetcher({"https://example.com/notes": ARTICLE_HTML})
        session = BrowserSession(fetcher, max_chars=120)
        session.open("https://example.com/notes", max_chars=20_000)
        narrow = session.open("https://example.com/notes")
        assert len(narrow.text) <= 120
        assert narrow.truncated is True
        assert session.pages_read == 2


class TestThePageBudget:
    """The budget is a session budget: it counts pages, not calls."""

    def test_a_session_may_read_the_pages_it_was_given(self):
        pages = {f"https://example.com/{n}": PLAIN_HTML for n in range(3)}
        session = BrowserSession(FakeFetcher(pages), max_pages=3)
        for n in range(3):
            session.open(f"https://example.com/{n}")
        assert session.pages_read == 3
        assert session.pages_left == 0

    def test_the_page_after_the_last_is_refused_and_names_the_budget(self):
        pages = {f"https://example.com/{n}": PLAIN_HTML for n in range(3)}
        session = BrowserSession(FakeFetcher(pages), max_pages=3)
        for n in range(3):
            session.open(f"https://example.com/{n}")
        with pytest.raises(BudgetExhausted) as refusal:
            session.open("https://example.com/3")
        message = str(refusal.value)
        assert "page budget" in message
        assert "3" in message
        assert "web_close" in message

    def test_a_refused_page_is_not_charged(self):
        pages = {f"https://example.com/{n}": PLAIN_HTML for n in range(2)}
        session = BrowserSession(FakeFetcher(pages), max_pages=1)
        session.open("https://example.com/0")
        with pytest.raises(BudgetExhausted):
            session.open("https://example.com/1")
        assert session.pages_read == 1

    def test_reopening_a_page_read_already_does_not_spend_the_budget(self):
        session = BrowserSession(
            FakeFetcher({"https://example.com/notes": ARTICLE_HTML}), max_pages=1
        )
        session.open("https://example.com/notes")
        session.open("https://example.com/notes")
        assert session.pages_read == 1

    def test_the_byte_budget_refuses_a_page_that_would_pass_it(self):
        session = BrowserSession(
            FakeFetcher({"https://example.com/notes": ARTICLE_HTML}), max_bytes=100
        )
        with pytest.raises(BudgetExhausted) as refusal:
            session.open("https://example.com/notes")
        assert "byte budget" in str(refusal.value)
        assert session.pages_read == 0
        assert session.bytes_read == 0

    def test_the_defaults_are_the_ones_the_proposal_names(self):
        session = BrowserSession(FakeFetcher({}))
        assert session.max_pages == DEFAULT_MAX_PAGES == 10
        assert session.max_depth == DEFAULT_MAX_DEPTH == 2
        assert session.max_chars == DEFAULT_MAX_CHARS

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"max_pages": 0},
            {"max_depth": -1},
            {"max_bytes": 0},
            {"cache_entries": 0},
        ],
    )
    def test_a_budget_that_means_nothing_is_refused(self, kwargs):
        with pytest.raises(ValueError):
            BrowserSession(FakeFetcher({}), **kwargs)


class TestTheNumbering:
    """An id belongs to the page it was read on, and to no other."""

    def test_follow_reads_the_page_a_target_points_at(self):
        pages = {
            "https://example.com/notes": ARTICLE_HTML,
            "https://example.com/archive?page=2": PLAIN_HTML,
        }
        session = BrowserSession(FakeFetcher(pages))
        view = session.open("https://example.com/notes")
        followed = session.follow(_id_of(view, "/archive?page=2"))
        assert followed.title == "Plain"
        assert session.pages_read == 2
        assert session.current == 2

    def test_follow_refuses_an_id_that_is_not_in_the_view(self):
        session = BrowserSession(FakeFetcher({"https://example.com/notes": ARTICLE_HTML}))
        view = session.open("https://example.com/notes")
        beyond = len(view.targets) + 5
        with pytest.raises(StaleTarget) as refusal:
            session.follow(beyond)
        message = str(refusal.value)
        assert str(beyond) in message
        assert f"1 to {len(view.targets)}" in message

    def test_follow_refuses_when_no_page_is_open(self):
        session = BrowserSession(FakeFetcher({}))
        with pytest.raises(StaleTarget) as refusal:
            session.follow(1)
        assert "no page open" in str(refusal.value)

    def test_an_id_from_the_page_before_is_refused_after_navigating_away(self):
        pages = {
            "https://example.com/notes": ARTICLE_HTML,
            "https://example.com/archive?page=2": PLAIN_HTML,
        }
        session = BrowserSession(FakeFetcher(pages))
        view = session.open("https://example.com/notes")
        gone = _id_of(view, "/terms")
        session.follow(_id_of(view, "/archive?page=2"))
        with pytest.raises(StaleTarget):
            session.follow(gone)


class TestTheDepthBudget:
    """``follow`` chains a little way, and then stops by name."""

    def test_a_chain_of_two_steps_from_the_opened_page_is_allowed(self):
        session = BrowserSession(FakeFetcher(_chain()))
        view = session.open("https://a.example.org/")
        view = session.follow(_id_of(view, "https://b.example.org/"))
        session.follow(_id_of(view, "https://c.example.org/"))
        assert session.depth == 2
        assert session.pages_read == 3

    def test_the_third_step_is_refused_and_names_the_depth(self):
        session = BrowserSession(FakeFetcher(_chain()))
        view = session.open("https://a.example.org/")
        view = session.follow(_id_of(view, "https://b.example.org/"))
        view = session.follow(_id_of(view, "https://c.example.org/"))
        with pytest.raises(BudgetExhausted) as refusal:
            session.follow(_id_of(view, "https://d.example.org/"))
        message = str(refusal.value)
        assert "depth budget" in message
        assert "2" in message
        assert session.pages_read == 3

    def test_opening_the_fourth_page_directly_is_still_allowed(self):
        """The depth is a limit on the chain, not on the reach."""
        session = BrowserSession(FakeFetcher(_chain()))
        view = session.open("https://a.example.org/")
        view = session.follow(_id_of(view, "https://b.example.org/"))
        session.follow(_id_of(view, "https://c.example.org/"))
        session.open("https://d.example.org/")
        assert session.depth == 0
        assert session.pages_read == 4


class TestTheHistory:
    """Back is a pop of what was read, and it costs nothing."""

    def test_back_returns_the_page_before_this_one(self):
        pages = {
            "https://example.com/notes": ARTICLE_HTML,
            "https://example.com/archive?page=2": PLAIN_HTML,
        }
        session = BrowserSession(FakeFetcher(pages))
        first = session.open("https://example.com/notes")
        session.follow(_id_of(first, "/archive?page=2"))
        returned = session.back()
        assert returned is first
        assert session.depth == 0

    def test_back_twice_returns_further_back(self):
        session = BrowserSession(FakeFetcher(_chain()))
        a = session.open("https://a.example.org/")
        b = session.follow(_id_of(a, "https://b.example.org/"))
        session.follow(_id_of(b, "https://c.example.org/"))
        assert session.current == 3
        assert session.back() is b
        assert session.back() is a
        assert session.current == 1

    def test_back_does_not_fetch_again(self):
        pages = {
            "https://example.com/notes": ARTICLE_HTML,
            "https://example.com/archive?page=2": PLAIN_HTML,
        }
        fetcher = FakeFetcher(pages)
        session = BrowserSession(fetcher)
        view = session.open("https://example.com/notes")
        session.follow(_id_of(view, "/archive?page=2"))
        asked = list(fetcher.asked)
        session.back()
        assert fetcher.asked == asked

    def test_back_with_one_page_is_refused_and_says_why(self):
        session = BrowserSession(FakeFetcher({"https://example.com/notes": ARTICLE_HTML}))
        session.open("https://example.com/notes")
        with pytest.raises(BrowserError) as refusal:
            session.back()
        assert "no page before this one" in str(refusal.value)

    def test_back_with_no_page_is_refused(self):
        session = BrowserSession(FakeFetcher({}))
        with pytest.raises(BrowserError) as refusal:
            session.back()
        assert "no page open" in str(refusal.value)

    def test_the_history_names_the_pages_in_order(self):
        session = BrowserSession(FakeFetcher(_chain()))
        session.open("https://a.example.org/")
        session.follow(1)
        assert session.history == (
            "https://a.example.org/",
            "https://b.example.org/",
        )


class TestClosing:
    """Close is a fresh budget, and nothing else."""

    def test_close_resets_the_page_budget(self):
        pages = {f"https://example.com/{n}": PLAIN_HTML for n in range(2)}
        session = BrowserSession(FakeFetcher(pages), max_pages=1)
        session.open("https://example.com/0")
        session.close()
        assert session.pages_read == 0
        session.open("https://example.com/1")
        assert session.pages_read == 1

    def test_close_resets_the_byte_budget(self):
        pages = {f"https://example.com/{n}": PLAIN_HTML for n in range(2)}
        session = BrowserSession(FakeFetcher(pages), max_bytes=600)
        session.open("https://example.com/0")
        session.close()
        assert session.bytes_read == 0

    def test_close_forgets_the_history_and_the_page(self):
        session = BrowserSession(FakeFetcher({"https://example.com/notes": ARTICLE_HTML}))
        session.open("https://example.com/notes")
        session.close()
        assert session.history == ()
        assert session.current_view is None
        assert session.current == 0

    def test_close_keeps_the_fetcher(self):
        fetcher = FakeFetcher({})
        session = BrowserSession(fetcher)
        session.close()
        assert session.fetcher is fetcher


class TestTheSummary:
    """The three counts the envelope of a tool result carries."""

    def test_the_summary_counts_where_the_session_is(self):
        session = BrowserSession(
            FakeFetcher({"https://example.com/notes": ARTICLE_HTML}), max_pages=3
        )
        session.open("https://example.com/notes")
        assert session.summary() == {"pages_read": 1, "pages_left": 2, "current": 1}

    def test_the_summary_of_a_missing_session_is_zeroed(self):
        assert session_summary(None) == {
            "pages_read": 0,
            "pages_left": 0,
            "current": 0,
        }

    def test_the_summary_of_a_session_is_its_own(self):
        session = BrowserSession(FakeFetcher({}), max_pages=4)
        assert session_summary(session) == session.summary()


class TestTheRulesOfTheSeam:
    """What the session may not do, whatever a model asks of it."""

    def test_the_session_offers_no_way_to_change_the_policy(self):
        """The fetcher is built by the caller; the model never reaches it."""
        session = BrowserSession(FakeFetcher({}))
        for forbidden in ("policy", "connector", "set_fetcher", "fetch"):
            assert not hasattr(session, forbidden), forbidden

    def test_the_session_reads_only_through_the_fetcher_it_was_given(self):
        fetcher = FakeFetcher(
            {
                "https://a.example.org/": _page_with_links("https://b.example.org/"),
                "https://b.example.org/": PLAIN_HTML,
            }
        )
        session = BrowserSession(fetcher)
        view = session.open("https://a.example.org/")
        session.follow(_id_of(view, "https://b.example.org/"))
        assert fetcher.asked == ["https://a.example.org/", "https://b.example.org/"]

    def test_a_refusal_of_the_fetcher_travels_through_unchanged(self):
        fetcher = FakeFetcher({}, error=HttpError("the server said 404", status=404))
        session = BrowserSession(fetcher)
        with pytest.raises(HttpError) as refusal:
            session.open("https://example.com/gone")
        assert refusal.value.status == 404
        assert session.pages_read == 0

    def test_a_visit_carries_the_depth_of_the_visit_and_not_of_the_page(self):
        session = BrowserSession(FakeFetcher(_chain()))
        session.open("https://a.example.org/")
        visit = session.current_visit
        assert isinstance(visit, PageVisit)
        assert visit.depth == 0
        assert visit.canonical == "https://a.example.org/"
