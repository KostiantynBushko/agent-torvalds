"""The `[web_search]` table of the configuration file, end to end.

Two halves are pinned together here.

The **application** owns the file: ``components/config.py`` decides where
it is, which layer wins, and where every value came from.  Its registry
now carries a ``[web_search]`` table, so the template teaches the
operator what may be written and ``\\config`` can say where it came from.

The **library** owns the search: it reads no file at all, and
``core.web_search.WebSearchConfig.from_config`` takes the three values
from anything that answers ``get`` with a dotted key.

What is pinned is the join between them: that the file is optional, that
an engine is what the file says, that the environment still wins over
the file, and that the keys of the registry and the keys of the module
are the same three strings.

Run with:
    pytest tests/test_web_search_config.py -v
"""

from pathlib import Path

import pytest

from components.config import SETTINGS, Config
from core.web_search import (
    DEFAULT_PROVIDERS,
    ENDPOINT_ENVIRONMENT_VARIABLE,
    KEY_LANGUAGE,
    KEY_PROVIDERS,
    KEY_SEARXNG_URL,
    WebSearchConfig,
    WebSearchConfigError,
    engine_from_config,
)
from core.web_search.model import SearchQuery
from core.web_search.tests.fixtures import (
    SEARXNG_PAYLOAD,
    StubTransport,
    json_answer,
)


def a_config(tmp_path: Path, text: str = "", **environment: str) -> Config:
    """A configuration of the agent over a file that this test owns.

    The environment is passed explicitly and never read: a test that
    inherits the variables of the machine is a test of the machine.
    """
    path = tmp_path / "config.toml"
    if text:
        path.write_text(text, encoding="utf-8")
    return Config(path=path, environ=dict(environment))


def an_engine(config: Config, transport=None):
    """The engine the file builds, through the one bridge there is."""
    return engine_from_config(
        WebSearchConfig.from_config(config),
        transport=transport if transport is not None else StubTransport(),
    )


# ---------------------------------------------------------------------------
# The configuration is optional
# ---------------------------------------------------------------------------


def test_no_file_is_a_working_installation(tmp_path):
    """The agent boots on the defaults, and says nothing is wrong."""
    config = a_config(tmp_path)

    assert config.present is False
    assert config.problems == []
    assert an_engine(config).providers == DEFAULT_PROVIDERS


def test_no_file_is_duckduckgo_then_wikipedia(tmp_path):
    """The first engine of the defaults is the one that needs no key."""
    config = a_config(tmp_path)

    assert WebSearchConfig.from_config(config).providers == (
        "duckduckgo",
        "wikipedia",
    )


def test_no_address_is_no_instance_asked(tmp_path):
    """Nobody's machine is guessed."""
    config = a_config(tmp_path)

    assert WebSearchConfig.from_config(config).searxng_url == ""
    assert "searxng" not in an_engine(config).providers


# ---------------------------------------------------------------------------
# The file decides
# ---------------------------------------------------------------------------


def test_the_file_decides_the_engines_and_their_order(tmp_path):
    """What is written is what is asked, in the order it was written."""
    config = a_config(
        tmp_path, '[web_search]\nproviders = "wikipedia,duckduckgo"\n'
    )

    assert an_engine(config).providers == ("wikipedia", "duckduckgo")


def test_the_file_says_where_the_value_came_from(tmp_path):
    """Four layers without provenance is a debugging nightmare."""
    config = a_config(tmp_path, '[web_search]\nproviders = "wikipedia"\n')

    config.get(KEY_PROVIDERS)

    assert "config.toml" in config.source(KEY_PROVIDERS)


def test_the_language_of_the_file_reaches_the_encyclopedia(tmp_path):
    """The setting is the host of the request, not a decoration."""
    config = a_config(
        tmp_path,
        '[web_search]\nproviders = "wikipedia"\nwikipedia_language = "de"\n',
    )
    transport = json_answer_transport()

    an_engine(config, transport).search(SearchQuery(text="a question"))

    assert transport.requests[0]["url"] == "https://de.wikipedia.org/w/api.php"


def test_the_address_of_the_file_is_the_instance_asked(tmp_path):
    """The instance of the file is the instance of the request."""
    config = a_config(
        tmp_path,
        '[web_search]\nproviders = "searxng"\n'
        'searxng_url = "http://127.0.0.1:8888"\n',
    )
    transport = json_answer_transport()

    an_engine(config, transport).search(SearchQuery(text="a question"))

    assert transport.requests[0]["url"].startswith("http://127.0.0.1:8888/")


def json_answer_transport() -> StubTransport:
    """A transport that answers both APIs of the module."""
    return StubTransport(default=json_answer(SEARXNG_PAYLOAD))


# ---------------------------------------------------------------------------
# The environment still wins
# ---------------------------------------------------------------------------


def test_the_environment_overrides_the_file(tmp_path):
    """The file sits under the variables, on purpose: nobody's shell changes."""
    config = a_config(
        tmp_path,
        '[web_search]\nsearxng_url = "http://127.0.0.1:1111"\n',
        TORVALDS_SEARXNG_URL="http://127.0.0.1:2222",
    )

    settings = WebSearchConfig.from_config(config)

    assert settings.searxng_url == "http://127.0.0.1:2222"
    assert "TORVALDS_SEARXNG_URL" in config.source(KEY_SEARXNG_URL)


def test_an_address_from_the_environment_adds_the_instance(tmp_path):
    """An operator who only has the variable keeps the behaviour of before."""
    config = a_config(
        tmp_path, TORVALDS_SEARXNG_URL="http://127.0.0.1:8888"
    )

    assert an_engine(config).providers == (
        "duckduckgo",
        "wikipedia",
        "searxng",
    )


def test_the_constant_of_the_module_is_the_variable_of_the_file():
    """Two spellings of one name are pinned to each other."""
    setting = next(s for s in SETTINGS if s.key == KEY_SEARXNG_URL)

    assert setting.env_var == ENDPOINT_ENVIRONMENT_VARIABLE


# ---------------------------------------------------------------------------
# A value that cannot be used
# ---------------------------------------------------------------------------


def test_the_keys_of_the_registry_are_the_keys_of_the_module():
    """The file, its template and the module carry the same keys.

    The three the search module **owns** are joined to its own ``KEY_*``
    constants, and no key of the module is missing from the file.  The table
    carries two more - whether the agent is given the search at all, and how
    many results it keeps when the model does not say - and those belong to
    the tool layer that hands the search to a model and not to the search
    itself: ``toolkits/web-toolkit/tests/test_settings.py`` pins them, and
    they are named here so that a third one cannot appear unnoticed.
    """
    keys = {setting.key for setting in SETTINGS if setting.section == "web_search"}

    owned_by_the_module = {KEY_PROVIDERS, KEY_SEARXNG_URL, KEY_LANGUAGE}
    owned_by_the_toolkit = {"web_search.enabled", "web_search.default_limit"}

    assert owned_by_the_module <= keys
    assert keys - owned_by_the_module == owned_by_the_toolkit


def test_the_template_teaches_the_section(tmp_path):
    """"What can I put in there?" has an answer, and it is the template."""
    template = a_config(tmp_path).default_template()

    assert "[web_search]" in template
    for key in (KEY_PROVIDERS, KEY_SEARXNG_URL, KEY_LANGUAGE):
        assert key.split(".", 1)[1] in template


def test_an_engine_that_does_not_exist_is_refused_by_name(tmp_path):
    """A typo in the file is not a silent search of another engine."""
    config = a_config(tmp_path, '[web_search]\nproviders = "duckduckgo,google"\n')

    with pytest.raises(WebSearchConfigError) as raised:
        WebSearchConfig.from_config(config)

    assert "google" in str(raised.value)
    assert KEY_PROVIDERS in str(raised.value)
