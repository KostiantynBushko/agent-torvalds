"""
The tests of the cleaning between the wire and the model.

The rules under test: a title and a snippet come back as text, a
tracking parameter is not part of a page, the canonical form compares
two visits of one page and stays followable, and a redirect wrapper of
a known engine is unwrapped.
"""

import pytest

from ..normalize import (
    absolute_url,
    canonical_url,
    clean_text,
    is_web_url,
    strip_tags,
    unwrap_redirect,
)


def test_the_entities_of_a_fragment_are_unescaped():
    """An engine escapes the text it shows."""
    assert clean_text("A &amp; B &mdash; C") == "A & B \u2014 C"


def test_the_whitespace_of_a_fragment_becomes_one_space():
    """A run of whitespace, the non-breaking space included, is a space."""
    assert clean_text("  a \n\t b\u00a0\u00a0c  ") == "a b c"


def test_an_empty_fragment_is_an_empty_string():
    """Nothing cleans into nothing, and never into a space."""
    assert clean_text("") == ""
    assert strip_tags("") == ""


def test_the_markup_of_a_snippet_is_removed():
    """The highlight of a search engine is markup, not text."""
    assert strip_tags('A <b>metasearch</b> engine &amp; more.') == (
        "A metasearch engine & more."
    )


def test_the_content_of_a_script_goes_with_the_tag():
    """A snippet that quotes a script quotes the wrong thing."""
    assert strip_tags("text <script>var x = 1;</script> tail") == "text tail"
    assert strip_tags("text <style>a { color: red }</style> tail") == "text tail"


@pytest.mark.parametrize(
    "url",
    ["https://example.org/", "http://example.org/page?q=1", "https://example.org"],
)
def test_a_web_url_is_a_web_url(url):
    """HTTP and HTTPS point at the web."""
    assert is_web_url(url) is True


@pytest.mark.parametrize(
    "url",
    ["", "mailto:someone@example.com", "javascript:void(0)", "/relative/path", "ftp://example.org"],
)
def test_a_url_that_does_not_point_at_the_web_is_not_one(url):
    """A result is followed by a browser."""
    assert is_web_url(url) is False


def test_the_canonical_form_drops_the_tracking_parameters():
    """A visit is not a page."""
    assert canonical_url(
        "https://example.org/page?utm_source=news&utm_medium=mail&gclid=abc"
    ) == "https://example.org/page"


def test_the_canonical_form_keeps_a_parameter_that_selects_the_page():
    """A query parameter that changes the document is part of it."""
    assert canonical_url(
        "https://example.org/search?q=rust&utm_campaign=x"
    ) == "https://example.org/search?q=rust"


def test_the_canonical_form_sorts_the_parameters():
    """The order of a query is not part of the page."""
    assert canonical_url("https://example.org/page?b=2&a=1") == (
        "https://example.org/page?a=1&b=2"
    )


def test_the_canonical_form_lowers_the_host_and_the_scheme():
    """The host is case-insensitive; the path is not."""
    assert canonical_url("HTTPS://Example.ORG/Path") == "https://example.org/Path"


def test_the_canonical_form_drops_a_default_port():
    """The port of the scheme is not part of the page."""
    assert canonical_url("https://example.org:443/page") == (
        "https://example.org/page"
    )
    assert canonical_url("http://example.org:80/page") == (
        "http://example.org/page"
    )


def test_the_canonical_form_keeps_a_port_that_is_not_the_default():
    """A service on another port is another page."""
    assert canonical_url("http://example.org:8080/page") == (
        "http://example.org:8080/page"
    )


def test_the_canonical_form_drops_the_fragment():
    """A section of a page is that page."""
    assert canonical_url("https://example.org/page#section") == (
        "https://example.org/page"
    )


def test_the_canonical_form_drops_a_trailing_slash():
    """Two spellings of one path are one path."""
    assert canonical_url("https://example.org/page/") == "https://example.org/page"
    assert canonical_url("https://example.org/") == "https://example.org/"


def test_the_canonical_form_does_not_drop_www():
    """Two hosts are two sites until their owner says otherwise."""
    assert canonical_url("https://www.example.org/") == "https://www.example.org/"


@pytest.mark.parametrize(
    "url", ["", "mailto:someone@example.com", "/relative", "javascript:void(0)"]
)
def test_the_canonical_form_of_a_url_outside_the_web_is_empty(url):
    """The empty string is the module saying *this is not a page*."""
    assert canonical_url(url) == ""


def test_a_link_is_resolved_against_the_page_it_was_found_on():
    """A relative link is a link."""
    assert absolute_url("https://example.org/a/b", "/c") == (
        "https://example.org/c"
    )
    assert absolute_url("https://example.org/a/b", "c") == (
        "https://example.org/a/c"
    )


def test_a_protocol_relative_link_takes_the_scheme_of_the_page():
    """A link of the form //host/path is a link of the page's scheme."""
    assert absolute_url("https://example.org/a", "//other.example.org/x") == (
        "https://other.example.org/x"
    )


def test_a_link_outside_the_web_is_resolved_into_nothing():
    """A mailto: in a result is not a page."""
    assert absolute_url("https://example.org/a", "mailto:x@example.org") == ""


def test_the_redirect_wrapper_of_duckduckgo_is_unwrapped():
    """The engine wraps every link, and the wrapper is not the page."""
    wrapped = (
        "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fpage"
        "&rut=4f1c"
    )

    assert unwrap_redirect(wrapped) == "https://example.org/page"


def test_the_redirect_wrapper_of_google_is_unwrapped():
    """The other known wrapper is unwrapped too."""
    assert unwrap_redirect(
        "https://www.google.com/url?q=https://example.org/page&sa=D"
    ) == "https://example.org/page"


def test_the_redirect_wrapper_of_bing_is_unwrapped():
    """The third known wrapper encodes its target in base64url, not a URL."""
    wrapped = (
        "https://www.bing.com/ck/a?!&&p=1f2e&ptn=3&ver=2&hsh=4"
        "&u=a1aHR0cHM6Ly93d3cucHl0aG9uLm9yZy8&ntb=1"
    )

    assert unwrap_redirect(wrapped) == "https://www.python.org/"


def test_the_wrapper_of_bing_without_its_prefix_is_unwrapped_too():
    """The prefix of the engine is a prefix, and the target is behind it."""
    wrapped = (
        "https://bing.com/ck/a?u=aHR0cHM6Ly9leGFtcGxlLm9yZy9wbGFpbi5odG1s"
    )

    assert unwrap_redirect(wrapped) == "https://example.org/plain.html"


def test_a_wrapper_of_bing_whose_target_is_not_the_web_is_left_alone():
    """A wrapper around a javascript: is not a page, whoever wrapped it."""
    url = "https://www.bing.com/ck/a?u=aWphdmFzY3JpcHQ6dm9pZCgwKQ"

    assert unwrap_redirect(url) == url


def test_a_page_of_bing_that_is_not_the_wrapper_is_left_alone():
    """The host is not the wrapper: a page of Bing has a query of its own."""
    url = "https://www.bing.com/search?u=a1aHR0cHM6Ly93d3cucHl0aG9uLm9yZy8"

    assert unwrap_redirect(url) == url


def test_a_wrapper_of_bing_that_does_not_decode_is_left_alone():
    """A value that is not base64url is a wrapper this module does not read."""
    url = "https://www.bing.com/ck/a?u=not-base64-at-all!!"

    assert unwrap_redirect(url) == url


def test_an_unknown_wrapper_is_left_alone():
    """A wrapper the module does not know is a page it must not guess about."""
    url = "https://example.org/redirect?to=https://other.example.org/"

    assert unwrap_redirect(url) == url


def test_a_wrapper_without_a_target_is_left_alone():
    """A wrapper that carries no target is not a target."""
    url = "https://duckduckgo.com/l/?rut=4f1c"

    assert unwrap_redirect(url) == url


def test_a_wrapper_whose_target_is_not_the_web_is_left_alone():
    """A wrapper around a javascript: is not a page either."""
    url = "https://duckduckgo.com/l/?uddg=javascript%3Avoid%280%29"

    assert unwrap_redirect(url) == url
