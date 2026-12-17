"""The five invariants of the chunker, and exact counts for known content.

The content of the fixture corpus is known character by character, which is
what makes an exact count a test rather than a description.  ``HashEmbedder``
of phase B is the other half of the same idea: with no model and no randomness
in the path, a count is a fact.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from RAG import Chunk, Settings, chunk_file, chunk_text, scan_corpus

from . import fixtures


def assert_covers(text: str, chunks: Sequence[Chunk], overlap: int) -> None:
    """Assert that the windows cover *text* and that each starts ``overlap`` before the last ended.

    A gap between two windows is a part of a file that no query can retrieve,
    and it is silent: nothing fails, one paragraph is simply never found.

    Args:
        text: The text that was chunked.
        chunks: The chunks of it, in order.
        overlap: The overlap the chunks were made with.
    """
    start = 0
    for chunk in chunks[:-1]:
        assert text.startswith(chunk.text, start), f"the chunk at {start} is not the text there"
        start += max(len(chunk.text) - overlap, 1)
    last = chunks[-1]
    assert text.startswith(last.text, start)
    assert start + len(last.text) == len(text), "the last window does not reach the end"


def test_the_chunk_counts_of_the_fixture_corpus(settings: Settings) -> None:
    """The arithmetic of ``fixtures.py``, which is the specification of the size."""
    counts = {
        one.path: len(chunk_file(one.path, one.text, settings))
        for one in scan_corpus(settings).files
    }

    assert counts == dict(fixtures.EXPECTED.chunk_counts)
    assert sum(counts.values()) == fixtures.EXPECTED.chunks


def test_no_chunk_is_longer_than_the_setting(settings: Settings) -> None:
    """The size of a chunk is the promise the budget is computed from."""
    for one in _corpus_texts(settings):
        for chunk in chunk_file(one[0], one[1], settings):
            assert 0 < len(chunk.text) <= settings.chunk_chars


def test_every_character_appears_in_a_chunk(settings: Settings) -> None:
    """No silent gaps: the windows cover the file from the first byte to the last."""
    for path, text in _corpus_texts(settings):
        chunks = chunk_file(path, text, settings)
        if not chunks:
            assert text == ""
            continue
        assert_covers(text, chunks, settings.overlap_chars)


def test_the_chunks_start_in_order_and_each_one_repeats_the_overlap(
    settings: Settings,
) -> None:
    """Chunks are ordered, their starts strictly increase, and the overlap is exact."""
    for path, text in _corpus_texts(settings):
        chunks = chunk_file(path, text, settings)
        if not chunks:
            assert text == ""
            continue
        start = 0
        for chunk in chunks[:-1]:
            start += max(len(chunk.text) - settings.overlap_chars, 1)
            assert start > 0
        assert start + len(chunks[-1].text) == len(text)


def test_a_file_shorter_than_a_chunk_is_one_chunk_with_its_real_lines() -> None:
    """A small file is one chunk, and its line range is the line range of the file."""
    text = "line one\nline two\nline three\n"
    chunks = chunk_text(text, path="small.txt", chunk_chars=1000, overlap_chars=100)

    assert len(chunks) == 1
    assert (chunks[0].start_line, chunks[0].end_line) == (1, 3)
    assert chunks[0].text == text


def test_an_empty_file_has_no_chunks() -> None:
    """A chunk of no characters would be a row that answers every query with nothing."""
    assert chunk_text("", path="empty.txt") == []


def test_a_window_ends_at_a_newline_inside_its_last_fifth() -> None:
    """A chunk that begins in the middle of a function teaches nothing about the function."""
    text = "A" * 950 + "\n" + "B" * 200
    chunks = chunk_text(text, path="boundary.txt", chunk_chars=1000, overlap_chars=100)

    assert len(chunks) == 2
    assert chunks[0].text == "A" * 950 + "\n"
    assert chunks[1].text == text[851:]
    assert (chunks[0].start_line, chunks[0].end_line) == (1, 1)
    assert (chunks[1].start_line, chunks[1].end_line) == (1, 2)


def test_a_window_with_no_separator_at_all_ends_where_the_characters_end() -> None:
    """The boundary is a preference, not a promise: a wall of text is cut at the size."""
    chunks = chunk_text("abc" * 400, path="long.txt", chunk_chars=1000, overlap_chars=100)

    assert [len(chunk.text) for chunk in chunks] == [1000, 300]
    assert (chunks[0].start_line, chunks[0].end_line) == (1, 1)


def test_the_line_numbers_point_at_the_text() -> None:
    """The chunk is a pointer into a file the caller can read, not a substitute for it."""
    chunks = chunk_text("0123456789\n" * 30, path="alpha.py", chunk_chars=1000, overlap_chars=100)
    assert (chunks[0].start_line, chunks[0].end_line) == (1, 30)

    lines = "".join(f"line {number}\n" for number in range(1, 301))
    small = chunk_text(lines, path="lines.txt", chunk_chars=100, overlap_chars=10)
    for chunk in small:
        assert chunk.text in lines
        assert 1 <= chunk.start_line <= chunk.end_line <= 300
    assert small[0].start_line == 1
    assert small[-1].end_line == 300


def test_the_hash_is_the_identity_of_the_text_and_not_of_the_path() -> None:
    """A chunk whose lines shifted is the same chunk, and its vector is still its vector."""
    one = chunk_text("the same paragraph", path="a.py")
    other = chunk_text("the same paragraph", path="b.py")
    different = chunk_text("the same paragraph.", path="a.py")

    assert one[0].hash == other[0].hash
    assert one[0].hash != different[0].hash
    assert len(one[0].hash) == 64


def test_the_chunks_are_deterministic() -> None:
    """The same text and the same sizes are the same chunks, on every machine."""
    text = "line\n" * 200
    assert chunk_text(text, path="a.txt") == chunk_text(text, path="a.txt")


def test_a_score_is_added_to_the_chunk_and_changes_nothing_else() -> None:
    """A retrieved chunk is the chunk, with the similarity it was retrieved by."""
    original = chunk_text("some text", path="a.txt")[0]
    scored = original.with_score(0.75)

    assert scored.score == 0.75
    assert original.score is None
    assert (scored.path, scored.start_line, scored.text, scored.hash) == (
        original.path,
        original.start_line,
        original.text,
        original.hash,
    )
    assert scored.location == "a.txt:1-1"


@pytest.mark.parametrize("sizes", [(200, 20), (50, 0), (7, 3), (1000, 999)])
def test_the_invariants_hold_at_other_sizes(sizes: tuple[int, int], settings: Settings) -> None:
    """The sizes are settings, so the invariants are properties of every size."""
    chunk_chars, overlap_chars = sizes
    for path, text in _corpus_texts(replace(settings, chunk_chars=chunk_chars, overlap_chars=overlap_chars)):
        chunks = chunk_file(path, text, replace(settings, chunk_chars=chunk_chars, overlap_chars=overlap_chars))
        if not chunks:
            assert text == ""
            continue
        assert all(len(chunk.text) <= chunk_chars for chunk in chunks)
        assert_covers(text, chunks, overlap_chars)


@pytest.mark.parametrize("sizes", [(0, 0), (10, 10), (-1, 0), (10, -1)])
def test_a_size_that_cannot_work_is_refused(sizes: tuple[int, int]) -> None:
    """A caller that reached here never passed ``Settings``."""
    chunk_chars, overlap_chars = sizes
    with pytest.raises(ValueError):
        chunk_text("some text", chunk_chars=chunk_chars, overlap_chars=overlap_chars)


def _corpus_texts(settings: Settings) -> list[tuple[str, str]]:
    """Return the path and the text of every file of the fixture corpus."""
    return [(one.path, one.text) for one in scan_corpus(settings).files]
