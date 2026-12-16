"""The embedder is an argument: a protocol, a fixture, and — in phase C — a model.

Phase B ships exactly one implementation.  ``HashEmbedder`` is a **fixture** and
not a retrieval strategy: it hashes the tokens of a text into a vector of fixed
size, so it retrieves the files that contain the words of the query and nothing
else.  A question that shares no word with the file that answers it is beyond it,
and section 11 of ``docs/proposals/rag-module.md`` says so plainly — the offline
suite proves the machinery, and accuracy is a number with a model in it.

What the fixture buys is the thing that cannot be bought any other way: the
whole of the module — corpus, chunker, manifest, store, index, commands — runs
end to end, deterministically, on a machine with no GPU, no model and no
network.  A suite that needs a language model to prove its arithmetic is a suite
that proves the model, not the arithmetic.

``Embedder`` is a protocol of three names, so that the real embedder of phase C
and any adapter of phase E attach behind it instead of replacing it.  Nothing in
this module type-checks for a concrete class, and ``isinstance(x, Embedder)``
works at runtime because the protocol is declared ``runtime_checkable``.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol, Sequence, runtime_checkable

from .errors import ProjectRagError
from .settings import Settings


@runtime_checkable
class Embedder(Protocol):
    """What the store and the index need of an embedder, and nothing more.

    Attributes:
        name: Recorded in the index and compared on open.  A vector of one
            space is not comparable with a vector of another, and this string
            is how the two are told apart (section 9.2).
        dimensions: The length of every vector this embedder returns.
    """

    name: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per text, in the order the texts came in.

        Args:
            texts: The texts to embed.  Order is the contract: a caller pairs
                the result with its own list by position, not by content.

        Returns:
            One vector per text, each of ``dimensions`` floats.
        """
        ...


class HashEmbedder:
    """The fixture: lexical, deterministic, and honest about being neither.

    The vector of a text is a histogram of its tokens — the positions chosen by
    ``blake2b``, the weights by counting — normalized to unit length.  Two texts
    that share a rare identifier land close together, which is exactly the
    property a test of retrieval needs: a query built from an identifier finds
    the file that contains it.

    Determinism is across runs, machines and Python versions, because
    ``blake2b`` is a fixed algorithm and the digest is truncated to a size that
    says so.  ``hash()`` and ``random`` are not used, and a test runs two
    processes to hold that.

    A text with no token at all — punctuation, or a single character — is the
    zero vector and does not raise: it is a text that resembles nothing, which
    is a fact about the text and not an error.
    """

    #: Recorded in the index and compared on open; the same string that
    #: ``Settings.embedder_name`` computes for ``embedder="hash"``.
    name = "hash-256"

    #: The length of the vector.  Small on purpose: the fixture is fast, and the
    #: size of a real embedding is the model's business.
    dimensions = 256

    #: What counts as a token: two characters or more of the lowercase letters,
    #: digits and underscores that an identifier is made of.
    token = re.compile(r"[a-z0-9_]{2,}")

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return the vector of each text, in order.

        Args:
            texts: The texts to embed.

        Returns:
            One vector of :attr:`dimensions` floats per text, each of unit
            length or all zeros.
        """
        return [self.one(text) for text in texts]

    def one(self, text: str) -> list[float]:
        """Return the vector of one text.

        Args:
            text: The text, of any length.

        Returns:
            A list of :attr:`dimensions` floats: the counts of the tokens,
            normalized, or all zeros when the text has no token.
        """
        vector = [0.0] * self.dimensions
        for token in self.token.findall(text.lower()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            vector[int.from_bytes(digest, "big") % self.dimensions] += 1.0

        norm = math.sqrt(sum(value * value for value in vector))
        if not norm:
            return vector
        return [value / norm for value in vector]


def embedder_for(settings: Settings) -> Embedder:
    """Return the embedder the settings name.

    Args:
        settings: The settings, whose ``embedder`` is ``hash`` or ``ollama``.

    Returns:
        The fixture embedder, for ``hash``.

    Raises:
        ProjectRagError: The settings name the embedder of phase C.  The module
            refuses by name rather than constructing something that cannot work:
            a build that reached for a model and failed halfway would have
            written nothing and cost an operator a debugging session.
    """
    if settings.embedder == "hash":
        return HashEmbedder()
    raise ProjectRagError(
        f"the embedder {settings.embedder_name} is phase C of docs/proposals/rag-module.md",
        "build with TORVALDS_RAG_EMBEDDER=hash for the fixture index, which is phase B",
    )


def embedder_named(name: str) -> Embedder:
    """Return the embedder an index was built with, by the name it recorded.

    Args:
        name: The name the index holds — ``hash-256`` today, the model of
            phase C later.

    Returns:
        The embedder of that name.

    Raises:
        ProjectRagError: The name is one this module cannot construct yet.
    """
    if name == HashEmbedder.name:
        return HashEmbedder()
    raise ProjectRagError(
        f"the index was built with {name}, which this module cannot construct yet",
        "rebuild the index with TORVALDS_RAG_EMBEDDER=hash, or wait for phase C",
    )
