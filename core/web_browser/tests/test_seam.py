"""
The tests of the seams and of the rules that keep them trustworthy.

Two rules of the proposal are properties of the package and not of a
function, so they are tested from outside it: importing the package opens
nothing and loads no parser (T1), and reading a page that has already
been fetched touches no socket (T2).  The rest is the wiring - the
fetcher a caller hands in is the fetcher that is used.
"""

import socket
import subprocess
import sys
from pathlib import Path

import pytest

from .. import (
    Connector,
    EgressPolicy,
    Fetcher,
    HttpFetcher,
    PinnedHttpConnector,
    PrivateAddress,
    default_fetcher,
    parse_page,
    read_page,
)
from .fixtures import ARTICLE_HTML, FakeConnector, page_of

#: The root of the repository, which is where a subprocess imports from.
ROOT = Path(__file__).resolve().parents[3]


def run_in_a_fresh_interpreter(code: str) -> subprocess.CompletedProcess:
    """Run a snippet in a new interpreter, rooted at the repository.

    Args:
        code: The program.

    Returns:
        The finished process.
    """
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


class TestImportOpensNothing:
    """T1 - no socket, no DNS and no client at import."""

    def test_importing_the_package_opens_no_socket(self):
        result = run_in_a_fresh_interpreter(
            "import socket\n"
            "def refuse(*args, **kwargs):\n"
            "    raise AssertionError('the package opened a socket at import')\n"
            "socket.create_connection = refuse\n"
            "socket.getaddrinfo = refuse\n"
            "import core.web_browser\n"
            "print('imported')\n"
        )
        assert result.returncode == 0, result.stderr
        assert "imported" in result.stdout

    def test_importing_the_package_loads_no_parser(self):
        # The parsers are heavy and the module that owns the tool must not
        # pay for them at import; they are loaded inside the call.
        result = run_in_a_fresh_interpreter(
            "import sys\n"
            "import core.web_browser\n"
            "loaded = [name for name in ('trafilatura', 'lxml') if name in sys.modules]\n"
            "print('loaded:', ','.join(loaded))\n"
        )
        assert result.returncode == 0, result.stderr
        # Exactly nothing: a parser in that list is a parser imported too early.
        assert result.stdout.strip() == "loaded:", result.stdout


class TestLoadingTheParserIsSilent:
    """Loading the parser prints nothing - in the tests and at the prompt.

    ``trafilatura.downloads`` imports ``urllib3.contrib.socks`` at import
    time; urllib3 warns from there when its optional SOCKS extra is
    missing, and the import then fails, which trafilatura catches.  The
    message belongs to a transport this package never uses, so the load is
    silenced at the single site that imports the parser.  A fresh
    interpreter is required to see it: the parser is loaded once per
    process, so an in-process test would find it already imported and
    observe nothing either way.
    """

    def test_loading_the_parser_writes_nothing_to_stderr(self):
        result = run_in_a_fresh_interpreter(
            "from core.web_browser.parse import _extractor\n"
            "print('loaded', _extractor().__name__)\n"
        )
        assert result.returncode == 0, result.stderr
        # The loader really ran: the test is not vacuous.
        assert result.stdout.strip() == "loaded trafilatura", result.stdout
        # And it said nothing at all on the way.
        assert result.stderr == "", result.stderr


class TestReadingOpensNothing:
    """T2 - a page that was fetched is read with no network at all."""

    @pytest.fixture
    def no_network(self, monkeypatch):
        """Make every attempt to reach the network fail inside the test."""

        def refuse(*args, **kwargs):
            raise AssertionError("reading a fetched page reached for the network")

        monkeypatch.setattr(socket, "create_connection", refuse)
        monkeypatch.setattr(socket, "getaddrinfo", refuse)

    def test_a_fetched_page_is_read_offline(self, no_network):
        view = parse_page(page_of(ARTICLE_HTML))
        assert view.title == "Notes on Reading"
        assert view.targets

    def test_read_page_with_a_fetcher_of_its_own_is_offline(self, no_network):
        view = read_page("https://example.com/notes", fetcher=_StubFetcher())
        assert view.title == "Notes on Reading"


class _StubFetcher:
    """A fetcher that answers from a saved page, and remembers the asks."""

    def __init__(self, page=None):
        """Build the fetcher.

        Args:
            page: The page to answer with.  The saved article when it is
                ``None``.
        """
        self.page = page if page is not None else page_of(ARTICLE_HTML)
        self.asked = []

    def fetch(self, url):
        """Answer with the saved page."""
        self.asked.append(url)
        return self.page


class TestTheSeams:
    """The two seams are structural, so a new implementation needs no base."""

    def test_a_fetcher_is_something_with_fetch(self):
        assert isinstance(_StubFetcher(), Fetcher)

    def test_a_connector_is_something_with_request(self):
        assert isinstance(FakeConnector(), Connector)
        assert isinstance(PinnedHttpConnector(), Connector)

    def test_the_reference_fetcher_is_a_fetcher(self):
        assert isinstance(HttpFetcher(), Fetcher)


class TestTheWiring:
    """The fetcher a caller hands in is the fetcher that is used."""

    def test_read_page_asks_the_fetcher_it_was_given(self):
        stub = _StubFetcher()
        read_page("https://example.com/notes", fetcher=stub)
        assert stub.asked == ["https://example.com/notes"]

    def test_read_page_passes_its_budgets(self):
        view = read_page("https://example.com/notes", fetcher=_StubFetcher(), max_chars=40)
        assert view.truncated is True
        assert len(view.text) == 40

    def test_the_default_fetcher_is_the_safe_one(self):
        fetcher = default_fetcher()
        assert isinstance(fetcher, HttpFetcher)
        assert isinstance(fetcher.policy, EgressPolicy)
        assert isinstance(fetcher.connector, PinnedHttpConnector)

    def test_the_default_policy_refuses_the_machine_it_runs_on(self):
        # The model server on the loopback port, and the metadata endpoint
        # of a cloud machine: the two addresses the policy exists for.
        fetcher = default_fetcher()
        for url in ("http://127.0.0.1:11434/api/tags", "http://169.254.169.254/latest/meta-data/"):
            with pytest.raises(PrivateAddress):
                fetcher.policy.resolve(url)

    def test_the_vocabulary_the_package_exports_is_there(self):
        import core.web_browser as package

        missing = [name for name in package.__all__ if not hasattr(package, name)]
        assert missing == []
