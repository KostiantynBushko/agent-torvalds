"""
The tests of the contract: the dataclasses are frozen, the view knows
when it is empty, and every refusal is one catchable type whose message
carries the reason a model has to read.

The vocabulary is the interface, so the names are held to it here rather
than wherever they happen to be raised.
"""

import dataclasses

import pytest

from ..model import (
    BadScheme,
    BrowserError,
    BudgetExhausted,
    FetchedPage,
    HttpError,
    KIND_LINK,
    NeedsJavaScript,
    NonHtmlContent,
    PageTarget,
    PageView,
    PrivateAddress,
    RedirectLoop,
    StaleTarget,
    Timeout,
    TooLarge,
)
from .fixtures import page_of


class TestFetchedPage:
    """The bytes and the facts about the request - nothing interpreted."""

    def test_a_success_status_is_ok(self):
        assert page_of(status=200).ok is True
        assert page_of(status=204).ok is True

    def test_a_failure_status_is_not_ok(self):
        assert page_of(status=404).ok is False
        assert page_of(status=500).ok is False

    def test_it_cannot_be_changed_after_the_fetch(self):
        page = page_of()
        with pytest.raises(dataclasses.FrozenInstanceError):
            page.status = 500

    def test_the_defaults_are_the_ones_a_page_without_redirects_has(self):
        page = FetchedPage(
            requested_url="https://example.com/",
            final_url="https://example.com/",
            status=200,
            content_type="text/html",
            body=b"<html></html>",
        )
        assert page.charset is None
        assert page.redirects == ()
        assert page.fetched_at == ""


class TestPageTarget:
    """One numbered thing the page may be navigated to."""

    def test_a_target_carries_its_address_by_default(self):
        target = PageTarget(id=1, kind=KIND_LINK, label="a link")
        assert target.url is None
        assert target.same_origin is False

    def test_the_kind_is_a_string_and_not_a_link_only_type(self):
        # The protocol has to survive the day a target is a button.
        target = PageTarget(id=2, kind="button", label="Sign in")
        assert target.kind == "button"

    def test_it_cannot_be_changed_after_the_view_was_built(self):
        target = PageTarget(id=1, kind=KIND_LINK, label="a link")
        with pytest.raises(dataclasses.FrozenInstanceError):
            target.id = 7


class TestPageView:
    """The page as the model reads it."""

    def test_a_page_with_text_is_not_empty(self):
        assert PageView(url="https://example.com/", title="t", text="words").is_empty is False

    def test_a_page_of_whitespace_is_empty(self):
        assert PageView(url="https://example.com/", title="t", text="  \n\t ").is_empty is True

    def test_a_view_without_a_body_is_empty(self):
        assert PageView(url="https://example.com/", title="", text="").is_empty is True

    def test_the_defaults_say_nothing_was_cut(self):
        view = PageView(url="https://example.com/", title="", text="")
        assert view.targets == ()
        assert view.dropped_targets == 0
        assert view.truncated is False
        assert view.warnings == ()


class TestTheRefusalVocabulary:
    """Every refusal is one catchable type, and the message is the reason."""

    @pytest.mark.parametrize(
        "refusal",
        [
            BadScheme("'file:///etc/passwd' carries file:, and this module fetches http:, https:"),
            PrivateAddress("the host resolves to 127.0.0.1, which is loopback"),
            NonHtmlContent("the answer is application/pdf, not HTML"),
            TooLarge("the body is larger than 5242880 bytes"),
            RedirectLoop("the redirect chain repeats a hop"),
            HttpError("'https://example.com/' answered with HTTP 404", status=404),
            NeedsJavaScript("the page is an application shell"),
            StaleTarget("there is no target 9; this view has 1 to 4"),
            BudgetExhausted("the budget of 10 pages is spent"),
            Timeout("the request did not answer within 10.0 seconds"),
        ],
    )
    def test_every_refusal_is_a_browser_error(self, refusal):
        assert isinstance(refusal, BrowserError)
        assert str(refusal).strip(), "a refusal must carry the reason in words"

    def test_the_classes_are_distinct(self):
        kinds = {
            BadScheme,
            PrivateAddress,
            NonHtmlContent,
            TooLarge,
            RedirectLoop,
            HttpError,
            NeedsJavaScript,
            StaleTarget,
            BudgetExhausted,
            Timeout,
        }
        assert len(kinds) == 10
        for kind in kinds:
            assert kind is not BrowserError

    def test_an_http_error_carries_the_status_and_the_url(self):
        refusal = HttpError("HTTP 503", status=503, url="https://example.com/x")
        assert refusal.status == 503
        assert refusal.url == "https://example.com/x"

    def test_an_http_error_without_an_answer_says_so_with_a_zero(self):
        refusal = HttpError("no answer")
        assert refusal.status == 0
        assert refusal.url == ""
