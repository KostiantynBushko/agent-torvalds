"""
The tests of the logging of the module.

The module is a **library**: it writes to the log under the **DEBUG**
level, and it never writes a record above it.  The tests prove that:

* a search writes records under the DEBUG level;
* the engine and the providers are covered;
* nothing is written above the DEBUG level - the module never raises
  the voice of the agent;
* nothing is written at all when the level is INFO;
* the module never configures the logging and never adds a handler.
"""

import logging

from ..engine import WebSearchEngine
from ..model import SearchQuery
from ..providers.duckduckgo import DuckDuckGoProvider
from ..providers.wikipedia import WikipediaProvider
from .fixtures import (
    DUCKDUCKGO_PAGE,
    WIKIPEDIA_PAYLOAD,
    StubProvider,
    StubTransport,
    html_answer,
    json_answer,
)


def records_of(caplog):
    """The records of the module, and of nothing else.

    Args:
        caplog: The records pytest captured.

    Returns:
        The records that come from ``core.web_search``.
    """
    return [
        record
        for record in caplog.records
        if record.name.startswith("core.web_search")
    ]


def messages_of(caplog):
    """The text of the records of the module.

    Args:
        caplog: The records pytest captured.

    Returns:
        The text of the records that come from ``core.web_search``.
    """
    return [record.getMessage() for record in records_of(caplog)]


def an_engine() -> WebSearchEngine:
    """An engine over two providers that answer from fixtures.

    Returns:
        The engine.
    """
    transport = StubTransport(
        answers={
            "https://html.duckduckgo.com/html/": html_answer(DUCKDUCKGO_PAGE),
            "https://en.wikipedia.org/w/api.php": json_answer(WIKIPEDIA_PAYLOAD),
        }
    )
    return WebSearchEngine(
        [
            DuckDuckGoProvider(transport=transport),
            WikipediaProvider(transport=transport),
        ]
    )


# ---------------------------------------------------------------------------
# The records
# ---------------------------------------------------------------------------


def test_a_search_is_written_to_the_log(caplog):
    """The engine says what it searched and what it cost."""
    engine = an_engine()

    with caplog.at_level(logging.DEBUG):
        engine.search("a question")

    messages = messages_of(caplog)
    assert messages, "the search wrote nothing to the log"
    assert any("a question" in message for message in messages)
    assert any("searched" in message for message in messages)


def test_the_providers_are_written_to_the_log(caplog):
    """A provider says how many results it found."""
    engine = an_engine()

    with caplog.at_level(logging.DEBUG):
        engine.search("a question")

    names = {record.name for record in records_of(caplog)}
    assert "core.web_search.engine" in names
    assert "core.web_search.providers.duckduckgo" in names
    assert "core.web_search.providers.wikipedia" in names


def test_a_failing_provider_is_written_to_the_log(caplog):
    """A failure of an engine is in the log, with its reason."""
    engine = WebSearchEngine(
        [StubProvider("stub", []), StubProvider("broken", error=ValueError("bug"))]
    )

    with caplog.at_level(logging.DEBUG):
        engine.search("a question")

    messages = messages_of(caplog)
    assert any("broken" in message and "bug" in message for message in messages)


def test_a_dropped_result_is_written_to_the_log(caplog):
    """A page that was already there is in the log."""
    from ..provider import RawResult

    engine = WebSearchEngine(
        [
            StubProvider(
                "stub",
                [
                    RawResult(title="One", url="https://example.org/page"),
                    RawResult(title="One", url="https://example.org/page#top"),
                ],
            )
        ]
    )

    with caplog.at_level(logging.DEBUG):
        engine.search("a question")

    messages = messages_of(caplog)
    assert any("duplicate" in message for message in messages)


# ---------------------------------------------------------------------------
# The level
# ---------------------------------------------------------------------------


def test_nothing_is_written_above_the_debug_level(caplog):
    """The module never raises the voice of the agent."""
    engine = an_engine()

    with caplog.at_level(logging.DEBUG):
        engine.search("a question")

    records = records_of(caplog)
    assert records, "the search wrote nothing to the log"
    assert all(record.levelno == logging.DEBUG for record in records)


def test_nothing_is_written_when_the_level_is_info(caplog):
    """The records of the module are found under the DEBUG level."""
    engine = an_engine()

    with caplog.at_level(logging.INFO):
        engine.search("a question")

    assert records_of(caplog) == []


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------


def test_the_module_never_configures_the_logging():
    """The module is a library: it does not touch the logging of the application."""
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level

    an_engine().search("a question")

    assert list(root.handlers) == handlers
    assert root.level == level
    assert logging.getLogger("core.web_search.engine").handlers == []
    assert logging.getLogger("core.web_search.transport").handlers == []
    assert logging.getLogger("core.web_search.providers.duckduckgo").handlers == []


def test_the_query_is_the_one_the_log_carries(caplog):
    """The log of a search names the question, not a summary of it."""
    engine = WebSearchEngine([StubProvider("stub", [])])

    with caplog.at_level(logging.DEBUG):
        engine.search(SearchQuery(text="the words of the question"))

    assert any(
        "the words of the question" in message for message in messages_of(caplog)
    )
