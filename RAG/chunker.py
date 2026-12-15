"""Bytes -> chunks, with the line numbers that make a chunk a pointer.

The unit is a character window and not a token window, because a character
window is what the investigation measured and what the budget is expressed
in: 1,000 characters is about 250 tokens, five of them about 1,250 — 15.3% of
an 8,192-token window.  At the 2,000 characters a text splitter reaches for
by default, one retrieval costs 30.5%, more than the median code file it
replaces (section 2.3 of ``docs/proposals/rag-module.md``).

**Boundaries.**  A window ends at the last ``"\\n\\n"`` — then ``"\\n"``, then a
space — inside its final 20%, and the next window starts ``overlap``
characters before that.  A chunk that begins in the middle of a function
signature teaches the model nothing about the function.

**Line numbers.**  ``start_line`` and ``end_line`` come from a ``bisect`` over
the offsets of the newlines, so a chunk is a pointer to a place in a file that
the caller can read — not a substitute for the file.

**The hash.**  A chunk is identified by the sha256 of its own text and by
nothing else: a chunk whose lines shift because a line was inserted above it
is the same chunk, and the vector that was paid for it is still its vector.
The path is not in the hash, so that the same paragraph in two files is
embedded once.
"""

from __future__ import annotations

import hashlib
from bisect import bisect_left
from dataclasses import dataclass, replace

from .settings import Settings


@dataclass(frozen=True)
class Chunk:
    """One window of one file.

    Attributes:
        path: The path **relative to the root**, in POSIX form — a rule of
            the type, and not of the caller (section 10).
        start_line: The first line of the window, counted from 1.
        end_line: The last line of the window, counted from 1 and inclusive.
        text: The characters of the window, verbatim.
        hash: The sha256 of ``text`` — the identity of the chunk.
        score: The similarity of the chunk to a query, once it is retrieved;
            ``None`` for a chunk that has not been.
    """

    path: str
    start_line: int
    end_line: int
    text: str
    hash: str
    score: float | None = None

    def with_score(self, score: float) -> Chunk:
        """Return the same chunk with the score of a retrieval."""
        return replace(self, score=score)

    @property
    def location(self) -> str:
        """Return ``path:first-last``, the way a report and a prompt write it."""
        return f"{self.path}:{self.start_line}-{self.end_line}"


def chunk_file(rel_path: str, text: str, settings: Settings) -> list[Chunk]:
    """Chunk one file with the sizes of the settings.

    Args:
        rel_path: The path relative to the root, in POSIX form.
        text: The decoded content of the file.
        settings: The settings that carry the two sizes.

    Returns:
        The chunks, in order.
    """
    return chunk_text(
        text,
        path=rel_path,
        chunk_chars=settings.chunk_chars,
        overlap_chars=settings.overlap_chars,
    )


def chunk_text(
    text: str,
    *,
    path: str = "",
    chunk_chars: int = 1000,
    overlap_chars: int = 100,
) -> list[Chunk]:
    """Chunk one text into windows of at most *chunk_chars* characters.

    An empty text produces no chunks: there is nothing to retrieve, and a
    chunk of no characters would be a row in the store that answers every
    query with nothing.

    Args:
        text: The text to chunk.
        path: The path the chunks are attributed to.
        chunk_chars: The largest size of one window, in characters.
        overlap_chars: How much of a window is repeated in the next one.

    Returns:
        The chunks, ordered, with their line numbers.

    Raises:
        ValueError: ``chunk_chars`` is not positive, or ``overlap_chars`` is
            not smaller than it.  A caller that reached here has settings
            that never passed ``Settings``.
    """
    if chunk_chars < 1:
        raise ValueError(f"chunk_chars must be at least 1, not {chunk_chars}")
    if overlap_chars < 0 or overlap_chars >= chunk_chars:
        raise ValueError(
            f"overlap_chars must be at least 0 and smaller than chunk_chars "
            f"({chunk_chars}), not {overlap_chars}"
        )
    if not text:
        return []

    newlines = [index for index, character in enumerate(text) if character == "\n"]
    chunks: list[Chunk] = []
    start = 0
    length = len(text)

    while start < length:
        end = _window_end(text, start, chunk_chars)
        body = text[start:end]
        chunks.append(
            Chunk(
                path=path,
                start_line=bisect_left(newlines, start) + 1,
                end_line=bisect_left(newlines, end - 1) + 1,
                text=body,
                hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
            )
        )
        if end >= length:
            break
        step = end - overlap_chars
        start = step if step > start else start + 1

    return chunks


def _window_end(text: str, start: int, chunk_chars: int) -> int:
    """Return the end of the window that begins at *start*.

    The window is at most ``chunk_chars`` characters, and it ends at the last
    separator of its final 20% when there is one: a blank line first, then a
    newline, then a space.  A window with no separator at all ends where the
    characters end.

    Args:
        text: The text being chunked.
        start: The offset the window begins at.
        chunk_chars: The largest size of the window.

    Returns:
        The offset the window ends at, exclusive, always greater than *start*.
    """
    length = len(text)
    end = min(start + chunk_chars, length)
    if end >= length:
        return length

    floor = max(end - max(chunk_chars // 5, 1), start)
    for separator in ("\n\n", "\n", " "):
        found = text.rfind(separator, floor, end)
        if found != -1:
            candidate = found + len(separator)
            if candidate > start:
                return candidate
    return end
