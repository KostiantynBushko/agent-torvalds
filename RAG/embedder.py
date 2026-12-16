"""The embedder is an argument: a protocol, a fixture, and a model.

``HashEmbedder`` is a **fixture** and not a retrieval strategy: it hashes the
tokens of a text into a vector of fixed size, so it retrieves the files that
contain the words of the query and nothing else.  A question that shares no word
with the file that answers it is beyond it, and section 11 of
``docs/proposals/rag-module.md`` says so plainly — the offline suite proves the
machinery, and accuracy is a number with a model in it.

``OllamaEmbedder`` is that model, and ``nomic-embed-text`` is the one the agent
already uses for its tool retriever.  It is never constructed by the offline
suite and never reached by it either: the client is imported inside the method
that opens a socket, so a caller that asked for the fixture pays for the fixture
and nothing else.

``Embedder`` is a protocol of three names, so that the real embedder and any
adapter of phase E attach behind it instead of replacing it.  Nothing in this
module type-checks for a concrete class, and ``isinstance(x, Embedder)`` works at
runtime because the protocol is declared ``runtime_checkable``.
"""

from __future__ import annotations

import hashlib
import math
import re
import time
from typing import TYPE_CHECKING, Protocol, Sequence, runtime_checkable

from .errors import EmbedderUnavailable, ProjectRagError
from .settings import Settings

if TYPE_CHECKING:  # pragma: no cover - the client is imported where it is used
    import httpx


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


class OllamaEmbedder:
    """The real embedder: a local model behind the HTTP API of Ollama.

    One request carries a batch of texts and returns one vector each, in the
    order they were sent — the API's contract and this class's, because the
    index pairs a vector with a chunk by position and by nothing else.  A batch
    that fails is attempted three times with a short backoff, and when the last
    attempt fails the caller gets :class:`EmbedderUnavailable` with the model and
    the address that were tried: an operator needs to know which two things to
    look at, and a traceback of ``httpx`` is not that.

    The client is imported **inside** the method that opens the socket.  R2 is
    about the module and not about the call: a caller that asked for
    ``HashEmbedder`` must not have imported an HTTP library on its behalf, and a
    suite that runs with sockets replaced by a raiser must still import this
    module.

    Dimensions are declared and then checked against every batch that comes
    back.  A model of another size is a refusal at the first batch rather than a
    matrix that silently cannot hold what was written into it.
    """

    #: Ollama's batch endpoint.  Not the older ``/api/embeddings``: one request
    #: for 64 texts is 64 times fewer connections, and the batching is the
    #: difference between a build of this project costing 96 requests and 6,081.
    endpoint = "/api/embed"

    #: How many texts travel in one request.  The proposal's number (section
    #: 7.4), and a size a local server answers in tens of milliseconds.
    batch = 64

    #: How many times one request is attempted before the model is called
    #: unavailable.  Three is the proposal's number: a cold server that is
    #: loading its weights fails the first request and passes the second.
    attempts = 3

    #: Seconds to wait after the first failure, doubled after each one.  A
    #: server that is starting up is not hammered, and a server that is absent
    #: costs under a second before the error.
    backoff = 0.25

    #: Seconds one request may take.  Generous, because the first request of a
    #: cold server loads the weights; finite, because a wedged server is not an
    #: answer.
    timeout = 120.0

    #: The dimensions of ``nomic-embed-text``: declared here, recorded in the
    #: index, and compared with what the server returns on every batch.
    dimensions = 768

    def __init__(
        self,
        model: str = "nomic-embed-text",
        base_url: str = "http://localhost:11434",
        *,
        transport: httpx.BaseTransport | None = None,
        backoff: float | None = None,
        attempts: int | None = None,
    ) -> None:
        """Store what to ask, and where.

        Args:
            model: The model of the embedding server.
            base_url: The address of the server; never a path of the machine.
            transport: The transport of the HTTP client, for a test that must
                answer without a socket.  ``None`` is the real one.
            backoff: Seconds before the first retry, when a caller needs it
                other than the default — a test does not wait.
            attempts: How many times a request is attempted, when a caller
                needs it other than the default.
        """
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.name = f"ollama:{model}"
        self.transport = transport
        if backoff is not None:
            self.backoff = backoff
        if attempts is not None:
            self.attempts = attempts

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per text, in batches of :attr:`batch`.

        Args:
            texts: The texts to embed, in the order the caller wants them back.

        Returns:
            One vector of :attr:`dimensions` floats per text, in that order —
            which is the whole contract, and why the batches are accumulated
            rather than returned as they arrive.

        Raises:
            EmbedderUnavailable: The server is not there, or it answered for
                three attempts with nothing usable.
            ProjectRagError: The server answered with a count or a length that
                disagrees with the declaration.
        """
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch):
            batch = list(texts[start : start + self.batch])
            vectors.extend(self._one_batch(batch))
        return vectors

    def _one_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed one batch, with the retries of :attr:`attempts`.

        Args:
            texts: The texts of this batch, at most :attr:`batch` of them.

        Returns:
            One vector per text, in order.

        Raises:
            EmbedderUnavailable: Every attempt failed.  The reason of the last
                one travels with the error.
        """
        import httpx  # inside the call, so that importing the module opens nothing

        payload = {"model": self.model, "input": texts}
        reason = ""
        for attempt in range(self.attempts):
            try:
                with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                    response = client.post(f"{self.base_url}{self.endpoint}", json=payload)
            except httpx.HTTPError as exc:
                reason = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code == 200:
                    return self._parse(response, len(texts))
                reason = f"HTTP {response.status_code}: {self._reason_of(response)}"
                if response.status_code != 429 and response.status_code < 500:
                    break  # a request the server rejected stays rejected

            if attempt + 1 < self.attempts:
                time.sleep(self.backoff * (2**attempt))

        raise EmbedderUnavailable(self.model, self.base_url, reason)

    def _parse(self, response: httpx.Response, count: int) -> list[list[float]]:
        """Return the vectors of one response, or refuse what it holds.

        Args:
            response: The response, already known to be a 200.
            count: How many texts were sent.

        Returns:
            One vector per text, in the order they were sent.

        Raises:
            EmbedderUnavailable: The body is not JSON, or has no embeddings.
            ProjectRagError: The count or the dimensions disagree with the
                declaration — the two ways an embedder can be confidently
                wrong about its own output.
        """
        try:
            data = response.json()
        except ValueError:
            raise EmbedderUnavailable(self.model, self.base_url, "the answer is not JSON") from None

        vectors = data.get("embeddings") if isinstance(data, dict) else None
        if not vectors:
            raise EmbedderUnavailable(
                self.model, self.base_url, f"the answer holds no embeddings: {self._reason_of(response)}"
            )
        if len(vectors) != count:
            raise ProjectRagError(
                f"the model {self.model} returned {len(vectors)} vectors for {count} texts",
                "order and one-per-text are the contract of Embedder.embed",
            )
        for vector in vectors:
            if len(vector) != self.dimensions:
                raise ProjectRagError(
                    f"the model {self.model} returned a vector of {len(vector)} values, "
                    f"not {self.dimensions}",
                    "the dimensions of an embedder are a declaration, not a suggestion",
                )
        return vectors

    def _reason_of(self, response: httpx.Response) -> str:
        """Return what the server said, in one short line.

        Args:
            response: The response of a failed request.

        Returns:
            The ``error`` field of the body when there is one, the body when
            there is not, and an empty string when there is neither.
        """
        try:
            error = response.json().get("error") or ""
        except (ValueError, AttributeError):
            error = ""
        return str(error or response.text or "").strip()[:200]


def embedder_for(settings: Settings) -> Embedder:
    """Return the embedder the settings name.

    Args:
        settings: The settings, whose ``embedder`` is ``hash`` or ``ollama``.

    Returns:
        ``HashEmbedder`` for ``hash``, and ``OllamaEmbedder`` for ``ollama``,
        with the model and the address the settings resolved.

    Raises:
        ProjectRagError: The settings name an embedder this module cannot
            construct.  ``Settings`` refuses those already, so this is the
            second lock on the same door.
    """
    if settings.embedder == "hash":
        return HashEmbedder()
    if settings.embedder == "ollama":
        return OllamaEmbedder(settings.embed_model, settings.ollama_base_url)
    raise ProjectRagError(
        f"the embedder {settings.embedder!r} is not one this module can construct",
        "name hash for the fixture index, or ollama for the model",
    )


def embedder_named(name: str, settings: Settings | None = None) -> Embedder:
    """Return the embedder an index was built with, by the name it recorded.

    Args:
        name: The name the index holds — ``hash-256``, or ``ollama:<model>``.
        settings: The settings the address of the server comes from, when the
            caller has them.  ``None`` means the default address, which is what
            a caller holding only a ``meta.json`` can honestly say.

    Returns:
        The embedder of that name, constructed and not yet used: nothing here
        reaches a socket.

    Raises:
        ProjectRagError: The name is one this module cannot construct.
    """
    if name == HashEmbedder.name:
        return HashEmbedder()

    if name.startswith("ollama:"):
        model = name.split(":", 1)[1]
        address = settings.ollama_base_url if settings is not None else Settings().ollama_base_url
        return OllamaEmbedder(model, address)

    raise ProjectRagError(
        f"the index was built with {name}, which this module cannot construct",
        "rebuild the index with --embedder hash or --embedder ollama",
    )
