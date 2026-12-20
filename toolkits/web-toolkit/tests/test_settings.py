"""The settings: the two switches, and the three numbers the tool layer owns.

Every test here hands the settings a loader of its own - a plain mapping - so
the suite never depends on the configuration of the machine it runs on.  That
is the same rule the rest of this repository's suites keep, and it is what makes
"the default is 8,000 and not 40,000" a statement a test can hold.
"""

from __future__ import annotations

import pytest

from ..settings import (
    BRAVE_KEY_ENVIRONMENT_VARIABLE,
    DEFAULT_CACHE_ENTRIES,
    DEFAULT_CACHE_TTL,
    DEFAULT_FOLLOW_SAME_ORIGIN,
    DEFAULT_MAX_CHARS,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    DEFAULT_MAX_TARGETS,
    DEFAULT_SEARCH_LIMIT,
    DEFAULT_TIMEOUT,
    KEY_BROWSE_ENABLED,
    KEY_CACHE_ENTRIES,
    KEY_FOLLOW_SAME_ORIGIN,
    KEY_MAX_CHARS,
    KEY_MAX_DEPTH,
    KEY_MAX_PAGES,
    KEY_MAX_TARGETS,
    KEY_SEARCH_DEFAULT_LIMIT,
    KEY_SEARCH_ENABLED,
    KEY_TIMEOUT,
    WebToolkitSettings,
)


def _loader(**values):
    """Build a loader that answers the dotted keys it was given.

    Args:
        **values: The key and its value, with dots written as underscores.

    Returns:
        A mapping that answers ``get``.
    """
    return {key.replace("__", "."): value for key, value in values.items()}


class TestTheDefaults:
    """The numbers the proposal chose, held one by one."""

    def test_the_settings_of_an_empty_loader_are_the_defaults(self):
        settings = WebToolkitSettings.from_config(_loader())
        assert settings.search_enabled is True
        assert settings.browse_enabled is True
        assert settings.search_default_limit == DEFAULT_SEARCH_LIMIT == 10
        assert settings.max_chars == DEFAULT_MAX_CHARS == 8_000
        assert settings.max_targets == DEFAULT_MAX_TARGETS == 60
        assert settings.max_pages == DEFAULT_MAX_PAGES == 10
        assert settings.max_depth == DEFAULT_MAX_DEPTH == 2
        assert settings.cache_ttl == DEFAULT_CACHE_TTL == 300
        assert settings.cache_entries == DEFAULT_CACHE_ENTRIES == 16
        assert settings.follow_same_origin is DEFAULT_FOLLOW_SAME_ORIGIN is True
        assert settings.timeout == DEFAULT_TIMEOUT == 10

    def test_the_page_budget_is_not_the_readers_forty_thousand(self):
        """The decision of section 7, held against the reader's own constant."""
        from core.web_browser.parse import DEFAULT_MAX_CHARS as READER_DEFAULT

        assert WebToolkitSettings().max_chars < READER_DEFAULT
        assert WebToolkitSettings().max_chars == 8_000

    def test_the_web_is_on_by_default(self):
        """A capability that works out of the box and is off is never found."""
        assert WebToolkitSettings().enabled is True


class TestTheKeys:
    """Every key the file may carry is read, by its dotted name."""

    def test_the_two_switches_are_read(self):
        settings = WebToolkitSettings.from_config(
            _loader(web_search__enabled=False, web_browser__enabled=False)
        )
        assert settings.search_enabled is False
        assert settings.browse_enabled is False
        assert settings.enabled is False

    def test_the_browser_numbers_are_read(self):
        settings = WebToolkitSettings.from_config(
            _loader(
                web_browser__max_chars=1500,
                web_browser__max_targets=5,
                web_browser__max_pages=3,
                web_browser__max_depth=1,
                web_browser__cache_entries=2,
                web_browser__follow_same_origin=False,
                web_browser__timeout=4,
            )
        )
        assert settings.max_chars == 1500
        assert settings.max_targets == 5
        assert settings.max_pages == 3
        assert settings.max_depth == 1
        assert settings.cache_entries == 2
        assert settings.follow_same_origin is False
        assert settings.timeout == 4

    def test_the_search_limit_is_read(self):
        settings = WebToolkitSettings.from_config(
            _loader(web_search__default_limit=4)
        )
        assert settings.search_default_limit == 4

    def test_the_search_settings_are_read_from_the_same_loader(self):
        """The three keys of the search module keep its own vocabulary."""
        settings = WebToolkitSettings.from_config(
            _loader(web_search__wikipedia_language="de")
        )
        assert settings.search.wikipedia_language == "de"

    def test_the_keys_are_the_dotted_names_of_the_file(self):
        assert KEY_SEARCH_ENABLED == "web_search.enabled"
        assert KEY_SEARCH_DEFAULT_LIMIT == "web_search.default_limit"
        assert KEY_BROWSE_ENABLED == "web_browser.enabled"
        assert KEY_MAX_CHARS == "web_browser.max_chars"
        assert KEY_MAX_TARGETS == "web_browser.max_targets"
        assert KEY_MAX_PAGES == "web_browser.max_pages"
        assert KEY_MAX_DEPTH == "web_browser.max_depth"
        assert KEY_CACHE_ENTRIES == "web_browser.cache_entries"
        assert KEY_FOLLOW_SAME_ORIGIN == "web_browser.follow_same_origin"
        assert KEY_TIMEOUT == "web_browser.timeout"


class TestTheReading:
    """A hand-written file is read, not trusted, and never raises at boot."""

    @pytest.mark.parametrize("value", [True, "true", "TRUE", "1", "yes", "on", 1])
    def test_every_spelling_of_a_true_flag_is_true(self, value):
        settings = WebToolkitSettings.from_config(_loader(web_browser__enabled=value))
        assert settings.browse_enabled is True

    @pytest.mark.parametrize("value", [False, "false", "FALSE", "0", "no", "off", 0])
    def test_every_spelling_of_a_false_flag_is_false(self, value):
        settings = WebToolkitSettings.from_config(_loader(web_browser__enabled=value))
        assert settings.browse_enabled is False

    def test_a_number_that_is_not_a_number_falls_back(self):
        settings = WebToolkitSettings.from_config(
            _loader(web_browser__max_pages="many")
        )
        assert settings.max_pages == DEFAULT_MAX_PAGES

    def test_an_empty_value_is_the_default(self):
        settings = WebToolkitSettings.from_config(_loader(web_browser__max_chars=""))
        assert settings.max_chars == DEFAULT_MAX_CHARS

    @pytest.mark.parametrize(
        "loader, field, expected",
        [
            ({"web_browser.max_pages": 0}, "max_pages", 1),
            ({"web_browser.max_chars": 0}, "max_chars", 1),
            ({"web_browser.max_depth": -5}, "max_depth", 0),
            ({"web_browser.cache_entries": 0}, "cache_entries", 1),
            ({"web_browser.cache_ttl": -1}, "cache_ttl", 0.0),
            ({"web_browser.timeout": 0}, "timeout", 0.1),
        ],
    )
    def test_a_number_below_the_smallest_is_clamped(self, loader, field, expected):
        settings = WebToolkitSettings.from_config(loader)
        assert getattr(settings, field) == expected

    def test_the_settings_are_frozen(self):
        settings = WebToolkitSettings()
        with pytest.raises(Exception):
            settings.max_pages = 99

    def test_the_settings_can_be_replaced_rather_than_mutated(self):
        original = WebToolkitSettings()
        changed = original.at(max_pages=2)
        assert changed.max_pages == 2
        assert original.max_pages == DEFAULT_MAX_PAGES


class TestTheKeyOfBrave:
    """The one engine of the web that is paid for - and where its key lives."""

    def test_the_key_is_read_from_the_environment(self, monkeypatch):
        """A key is a secret, and this project keeps its secrets there."""
        monkeypatch.setenv(BRAVE_KEY_ENVIRONMENT_VARIABLE, "a-key-of-a-plan")

        assert WebToolkitSettings.from_config(_loader()).brave_api_key == "a-key-of-a-plan"

    def test_a_key_of_spaces_is_no_key(self, monkeypatch):
        """A line that carries whitespace carries nothing."""
        monkeypatch.setenv(BRAVE_KEY_ENVIRONMENT_VARIABLE, "   ")

        assert WebToolkitSettings.from_config(_loader()).brave_api_key == ""

    def test_no_key_in_the_environment_is_the_empty_string(self, monkeypatch):
        """The default is off: nobody spends the quota of a plan by accident."""
        monkeypatch.delenv(BRAVE_KEY_ENVIRONMENT_VARIABLE, raising=False)

        assert WebToolkitSettings.from_config(_loader()).brave_api_key == ""

    def test_the_key_is_not_a_row_of_the_file(self, monkeypatch):
        """The file is printed by the template: a secret is never in it."""
        monkeypatch.delenv(BRAVE_KEY_ENVIRONMENT_VARIABLE, raising=False)

        settings = WebToolkitSettings.from_config(
            _loader(web_search={"brave_api_key": "a-key-of-a-file"})
        )

        assert settings.brave_api_key == ""

    def test_the_providers_of_the_file_may_name_brave(self):
        """The engine of the toolkit is a name the search accepts."""
        settings = WebToolkitSettings.from_config(
            _loader(web_search__providers="brave,wikipedia")
        )

        assert settings.search.providers == ("brave", "wikipedia")
