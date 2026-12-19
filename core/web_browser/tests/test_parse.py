"""
The tests of the reading of a page - the layer a browser backend
inherits unchanged.

The pages are saved HTML and the assertions are about what a reader gets:
the structure that survives into Markdown, the title the page states, the
targets in document order and numbered from one, what was cut, and which
failure is a refusal rather than a warning.
"""

import pytest

from ..model import KIND_LINK, NeedsJavaScript, PageTarget
from ..parse import DEFAULT_MAX_CHARS, _without_prolog, parse_page
from .fixtures import (
    ARTICLE_HTML,
    BROKEN_HTML,
    LABELS_HTML,
    LINKS_ONLY_HTML,
    PLAIN_HTML,
    SHELL_HTML,
    SHELL_WITH_TEXT_HTML,
    TITLED_HTML,
    XXE_HTML,
    page_of,
)


class TestTheMarkdown:
    """The structure of the page survives the extraction."""

    def test_the_heading_survives(self):
        view = parse_page(page_of(ARTICLE_HTML))
        assert "# Notes on Reading" in view.text

    def test_a_section_heading_survives(self):
        assert "## What survives" in parse_page(page_of(ARTICLE_HTML)).text

    def test_the_list_survives(self):
        text = parse_page(page_of(ARTICLE_HTML)).text
        assert "- the headings" in text
        assert "- the lists" in text

    def test_the_table_survives(self):
        text = parse_page(page_of(ARTICLE_HTML)).text
        assert "| noun |" in text
        assert "|---|" in text

    def test_the_link_survives_with_its_address(self):
        assert "](https://other.example.org/page" in parse_page(page_of(ARTICLE_HTML)).text

    def test_the_markup_does_not_survive(self):
        text = parse_page(page_of(ARTICLE_HTML)).text
        assert "<p>" not in text
        assert "<div" not in text

    def test_a_broken_document_is_still_read(self):
        view = parse_page(page_of(BROKEN_HTML))
        assert "An unclosed paragraph" in view.text
        assert [target.label for target in view.targets] == ["a link"]


class TestTheTitle:
    """The title is the one the page states about itself."""

    def test_the_heading_of_the_content_beats_the_name_of_the_site(self):
        # <title> is "The Site - An Article"; <h1> is "An Article".
        assert parse_page(page_of(TITLED_HTML)).title == "An Article"

    def test_a_page_without_a_heading_uses_its_title_element(self):
        assert parse_page(page_of(PLAIN_HTML)).title == "Plain"

    def test_a_page_that_states_nothing_has_no_title(self):
        assert parse_page(page_of(BROKEN_HTML)).title == ""


class TestTheTargets:
    """The numbering is the protocol: document order, from one."""

    def test_the_ids_are_one_based_and_in_document_order(self):
        view = parse_page(page_of(ARTICLE_HTML))
        assert [target.id for target in view.targets] == list(
            range(1, len(view.targets) + 1)
        )
        assert view.targets[0].label == "Home"

    def test_a_target_is_a_link_today(self):
        assert all(target.kind == KIND_LINK for target in parse_page(page_of(ARTICLE_HTML)).targets)

    def test_a_relative_link_is_made_absolute(self):
        urls = [target.url for target in parse_page(page_of(ARTICLE_HTML)).targets]
        assert "https://example.com/archive" in urls

    def test_a_link_that_repeats_is_one_target(self):
        urls = [target.url for target in parse_page(page_of(ARTICLE_HTML)).targets]
        assert len(urls) == len(set(urls))

    def test_a_tracking_parameter_is_not_part_of_the_target(self):
        urls = [target.url for target in parse_page(page_of(ARTICLE_HTML)).targets]
        assert any("other.example.org/page" in url for url in urls)
        assert not any("utm_source" in url for url in urls)

    def test_a_link_that_is_not_the_web_is_not_a_target(self):
        urls = " ".join(target.url or "" for target in parse_page(page_of(ARTICLE_HTML)).targets)
        assert "mailto:" not in urls
        assert "javascript:" not in urls

    def test_the_origin_is_reported(self):
        targets = {target.url: target for target in parse_page(page_of(ARTICLE_HTML)).targets}
        assert targets["https://example.com/archive"].same_origin is True
        assert targets["https://other.example.org/page"].same_origin is False

    def test_a_link_without_text_is_labelled_by_what_the_page_says(self):
        labels = [target.label for target in parse_page(page_of(LABELS_HTML)).targets]
        assert labels[0] == "Plain text"
        assert labels[1] == "A titled link"
        assert labels[2] == "An aria label"

    def test_a_link_that_says_nothing_at_all_is_labelled_by_its_address(self):
        assert parse_page(page_of(LABELS_HTML)).targets[3].label == "https://example.com/bare"

    def test_a_page_of_links_is_navigable_and_quotable(self):
        view = parse_page(page_of(LINKS_ONLY_HTML))
        assert [target.id for target in view.targets] == [1, 2, 3]
        assert view.is_empty is False


class TestTheBudgetOfTargets:
    """What was cut is reported, and the numbering stays honest."""

    def test_a_page_within_the_budget_cuts_nothing(self):
        view = parse_page(page_of(ARTICLE_HTML), max_targets=100)
        assert view.dropped_targets == 0
        assert not any("target budget" in warning for warning in view.warnings)

    def test_a_page_over_the_budget_keeps_the_first_ones_and_says_how_many(self):
        full = parse_page(page_of(ARTICLE_HTML), max_targets=100)
        cut = parse_page(page_of(ARTICLE_HTML), max_targets=2)
        assert len(cut.targets) == 2
        assert [target.id for target in cut.targets] == [1, 2]
        assert cut.dropped_targets == len(full.targets) - 2
        assert any("target budget" in warning for warning in cut.warnings)

    def test_a_budget_of_none_keeps_no_target(self):
        view = parse_page(page_of(ARTICLE_HTML), max_targets=0)
        assert view.targets == ()
        assert view.dropped_targets > 0


class TestTheBudgetOfCharacters:
    """The text is cut at a character budget, and the caller is told."""

    def test_a_page_within_the_budget_is_not_truncated(self):
        view = parse_page(page_of(ARTICLE_HTML))
        assert view.truncated is False
        assert not any("cut at" in warning for warning in view.warnings)

    def test_a_page_over_the_budget_is_cut_and_flagged(self):
        view = parse_page(page_of(ARTICLE_HTML), max_chars=60)
        assert view.truncated is True
        assert len(view.text) == 60
        assert any("cut at 60 characters" in warning for warning in view.warnings)

    def test_the_default_budget_is_the_one_the_module_documents(self):
        assert DEFAULT_MAX_CHARS == 40_000


class TestTheCharset:
    """The authority is the BOM, then the header, then the document."""

    def test_a_body_the_header_declared_is_read_with_it(self):
        body = (
            "<html><head><title>Café</title></head><body><p>Un café très "
            "long, avec une phrase qui continue encore un moment.</p></body></html>"
        ).encode("latin-1")
        assert parse_page(page_of(body, charset="iso-8859-1")).title == "Café"

    def test_a_byte_order_mark_is_read_before_the_header(self):
        body = "\ufeff<html><head><title>Marked</title></head><body><p>Prose that is long enough to be read as the content.</p></body></html>".encode("utf-8")
        assert parse_page(page_of(body, charset="iso-8859-1")).title == "Marked"

    def test_a_document_that_contradicts_its_header_is_read_and_the_reader_is_told(self):
        body = b"""<html><head><meta charset="iso-8859-1"><title>Contradiction</title></head>
<body><p>Prose that is long enough to be read as the content of the page.</p></body></html>"""
        view = parse_page(page_of(body, charset="utf-8"))
        assert any("declares" in warning for warning in view.warnings)

    def test_a_charset_this_machine_does_not_know_is_a_warning_not_a_crash(self):
        view = parse_page(page_of(ARTICLE_HTML, charset="no-such-charset"))
        assert view.is_empty is False
        assert any("not one this machine knows" in warning for warning in view.warnings)


class TestNothingThePageDeclares:
    """A prolog is removed, not interpreted.

    The page is the payload of Snyk's lesson on XXE: an XML declaration, a
    document type declaration with an internal subset, and an entity that
    names a local file and is asked for in the text.  A page is untrusted
    input, so what it declares cannot be a way to read the disk - and the
    reading of the page does not depend on a parser that happens to be
    configured well today.
    """

    def test_the_entity_is_not_resolved(self):
        text = parse_page(page_of(XXE_HTML)).text
        assert "root:x:0:0" not in text
        assert "/bin/bash" not in text

    def test_the_reference_stays_the_text_it_was_written_as(self):
        assert "&xxe;" in parse_page(page_of(XXE_HTML)).text

    def test_the_declaration_is_not_carried_into_the_text(self):
        text = parse_page(page_of(XXE_HTML)).text
        assert "<!ENTITY" not in text
        assert "]>" not in text

    def test_the_page_is_still_read(self):
        view = parse_page(page_of(XXE_HTML))
        assert view.title == "Favourites"
        assert [target.label for target in view.targets] == ["Basil"]

    def test_the_prolog_is_what_was_removed(self):
        # The rule is the removal and not the parser behind it: the text
        # handed to the extractor and to the DOM builder carries neither a
        # declaration nor a document type.
        without = _without_prolog(XXE_HTML.decode("iso-8859-1"))
        assert without.lstrip().startswith("<html>")
        assert "<!DOCTYPE" not in without
        assert "<?xml" not in without


class TestWhatIsRefusedAndWhatIsOnlyAWarning:
    """A suspicion is a warning; a fact is a refusal."""

    def test_an_empty_body_is_a_refusal(self):
        with pytest.raises(NeedsJavaScript) as refusal:
            parse_page(page_of(b""))
        assert "empty body" in str(refusal.value)

    def test_a_body_of_whitespace_is_a_refusal_too(self):
        with pytest.raises(NeedsJavaScript):
            parse_page(page_of(b"   \n\t  "))

    def test_an_application_shell_with_no_text_is_refused_by_name(self):
        # The observable of the proposal: the model is told it could not
        # read the page, not shown an empty one.
        with pytest.raises(NeedsJavaScript) as refusal:
            parse_page(page_of(SHELL_HTML))
        message = str(refusal.value)
        assert "application shell" in message
        assert "does not render JavaScript" in message

    def test_a_shell_that_left_some_text_keeps_it_and_gains_a_warning(self):
        view = parse_page(page_of(SHELL_WITH_TEXT_HTML))
        assert "needs JavaScript for the interactive parts" in view.text
        assert any("looks like an application shell" in warning for warning in view.warnings)

    def test_a_page_with_no_readable_text_but_no_shell_is_a_warning(self):
        view = parse_page(page_of(b"<html><body><img src='/x.png'><div>  </div></body></html>"))
        assert view.is_empty is True
        assert any("no readable text" in warning for warning in view.warnings)


class TestTheViewItReports:
    """The view carries the address it was served from."""

    def test_the_url_is_the_final_one(self):
        view = parse_page(
            page_of(ARTICLE_HTML, final_url="https://example.com/elsewhere", redirects=())
        )
        assert view.url == "https://example.com/elsewhere"

    def test_a_target_is_the_contract_type(self):
        assert isinstance(parse_page(page_of(ARTICLE_HTML)).targets[0], PageTarget)
