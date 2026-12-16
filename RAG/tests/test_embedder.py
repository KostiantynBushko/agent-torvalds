"""The two embedders, and the machinery each one is responsible for.

What is worth proving here is not retrieval quality — a hashed histogram has none
to prove — but the properties the rest of the module leans on: the same text
gives the same vector in another process, the count and the order of the vectors
are the contract, and a text with no token is the zero vector rather than an
exception.

The model is held to the same contract without a model: ``httpx.MockTransport``
answers in place of the server, so the batching, the retries and the four ways a
response can be wrong are exercised in the offline suite, on a machine with no
Ollama.  What cannot be exercised without a server is whether the model retrieves
well, and that is ``test_integration.py`` and nowhere else.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from RAG import HashEmbedder, OllamaEmbedder, Settings, embedder_for, embedder_named
from RAG.errors import EmbedderUnavailable, ProjectRagError


def test_the_name_is_the_one_the_settings_compute() -> None:
    """The index records a name, and there is one place that computes it."""
    assert HashEmbedder().name == Settings(embedder="hash").embedder_name
    assert embedder_for(Settings(embedder="hash")).name == HashEmbedder.name
    assert embedder_named(HashEmbedder.name).name == HashEmbedder.name


def test_the_model_is_constructed_by_name_and_compared_by_it() -> None:
    """The name is what an index records, and both directions reconstruct it."""
    settings = Settings(embedder="ollama", embed_model="nomic-embed-text")
    constructed = embedder_for(settings)

    assert constructed.name == settings.embedder_name == "ollama:nomic-embed-text"
    assert constructed.dimensions == 768
    assert embedder_named("ollama:nomic-embed-text", settings).name == constructed.name
    assert embedder_named("ollama:nomic-embed-text", settings).base_url == settings.ollama_base_url


def test_a_name_this_module_cannot_construct_is_refused() -> None:
    """An index of a space nobody can rebuild is an error with a hint, not a search."""
    with pytest.raises(ProjectRagError) as raised:
        embedder_named("openai:text-embedding-3-small")

    assert "cannot construct" in raised.value.message
    assert "--embedder" in raised.value.hint


def test_a_vector_has_the_declared_length_and_unit_length() -> None:
    """``dimensions`` is a declaration the store and the matrix are sized by."""
    embedder = HashEmbedder()
    vector = embedder.embed(["the window is a thousand characters"])[0]

    assert len(vector) == embedder.dimensions == 256
    assert sum(value * value for value in vector) == pytest.approx(1.0)


def test_a_text_with_no_token_is_the_zero_vector() -> None:
    """Punctuation resembles nothing, which is a fact about the text."""
    embedder = HashEmbedder()
    vector = embedder.one("--- !! ,, ;")

    assert len(vector) == embedder.dimensions
    assert set(vector) == {0.0}


def test_batching_preserves_order() -> None:
    """A caller pairs the result with its own list by position, not by content."""
    embedder = HashEmbedder()
    texts = ["alpha", "beta", "gamma delta", ""]

    batched = embedder.embed(texts)
    assert batched == [embedder.one(text) for text in texts]
    assert batched[0] != batched[1]


def test_the_same_text_gives_the_same_vector_in_another_process() -> None:
    """Determinism across runs and processes: ``hash()`` and ``random`` are absent."""
    code = (
        "from RAG import HashEmbedder\n"
        "vector = HashEmbedder().one('the retry loop backs off')\n"
        "print(','.join(f'{value:.9f}' for value in vector))\n"
    )
    root = Path(__file__).resolve().parents[2]

    first = subprocess.run(
        [sys.executable, "-c", code], cwd=str(root), capture_output=True, text=True, timeout=120, check=False
    )
    second = subprocess.run(
        [sys.executable, "-c", code], cwd=str(root), capture_output=True, text=True, timeout=120, check=False
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout
    assert first.stdout.strip() != ""


def test_two_texts_that_share_a_token_are_closer_than_two_that_do_not() -> None:
    """The property the offline suite rests on: a rare identifier finds its file."""
    embedder = HashEmbedder()
    query = embedder.one("window overlap")
    neighbour = embedder.one("the overlap of the window is a hundred characters")
    stranger = embedder.one("apt install a package and remove it")

    def cosine(first: list[float], second: list[float]) -> float:
        return sum(one * two for one, two in zip(first, second))

    assert cosine(query, neighbour) > cosine(query, stranger)


# --- the model, answered by a transport instead of a socket -----------------------------

def _transport(handler):
    """Return a transport that answers from ``handler`` and opens no socket.

    Args:
        handler: The function that turns a request into a response.

    Returns:
        The transport, for ``OllamaEmbedder(transport=...)``.
    """
    import httpx

    return httpx.MockTransport(handler)


def _vectors(count: int, dimensions: int = 768) -> dict[str, list[list[float]]]:
    """Return a body of ``count`` vectors, each of the given length."""
    return {"embeddings": [[0.5] * dimensions for _ in range(count)]}


def test_a_batch_is_one_request_and_the_order_survives_it() -> None:
    """150 texts are three requests, and the vector of a text is its own."""
    import json

    texts = ["x" * length for length in range(1, 151)]
    sizes: list[int] = []

    def handler(request):
        import httpx

        sent = json.loads(request.content)["input"]
        sizes.append(len(sent))
        return httpx.Response(200, json={"embeddings": [[float(len(text))] + [0.0] * 767 for text in sent]})

    embedder = OllamaEmbedder(transport=_transport(handler))
    vectors = embedder.embed(texts)

    assert sizes == [64, 64, 22]
    assert len(vectors) == len(texts)
    assert [vector[0] for vector in vectors] == [float(len(text)) for text in texts]


def test_a_request_that_fails_twice_is_attempted_a_third_time() -> None:
    """A cold server fails the first request while it loads, and answers the next."""
    import httpx

    calls: list[int] = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(500, json={"error": "the model is loading"})
        return httpx.Response(200, json=_vectors(1))

    embedder = OllamaEmbedder(transport=_transport(handler), backoff=0.0)
    assert len(embedder.embed(["anything"])) == 1
    assert len(calls) == 3


def test_a_request_the_server_rejects_is_not_retried() -> None:
    """A 404 means the model is not there; asking three times does not help."""
    import httpx

    calls: list[int] = []

    def handler(request):
        calls.append(1)
        return httpx.Response(404, json={"error": "model 'nope' not found"})

    embedder = OllamaEmbedder("nope", "http://example.invalid:11434", transport=_transport(handler), backoff=0.0)

    with pytest.raises(EmbedderUnavailable) as raised:
        embedder.embed(["anything"])

    assert len(calls) == 1
    assert "not found" in raised.value.message
    assert "http://example.invalid:11434" in raised.value.message


def test_a_server_that_is_not_there_names_the_model_and_the_address() -> None:
    """The operator gets two things to look at, and never a traceback of httpx."""
    import httpx

    def handler(request):
        raise httpx.ConnectError("connection refused")

    embedder = OllamaEmbedder("nomic-embed-text", "http://localhost:1", transport=_transport(handler), backoff=0.0)

    with pytest.raises(EmbedderUnavailable) as raised:
        embedder.embed(["anything"])

    assert "nomic-embed-text" in raised.value.message
    assert "http://localhost:1" in raised.value.message
    assert "connection refused" in raised.value.message


def test_a_vector_of_another_length_is_refused_at_the_first_batch() -> None:
    """A model of another size would fill a matrix that cannot hold it."""
    import httpx

    def handler(request):
        return httpx.Response(200, json=_vectors(1, dimensions=3))

    embedder = OllamaEmbedder(transport=_transport(handler), backoff=0.0)

    with pytest.raises(ProjectRagError) as raised:
        embedder.embed(["anything"])

    assert "not 768" in raised.value.message


def test_a_response_without_embeddings_is_unavailable_and_not_a_crash() -> None:
    """A 200 that says nothing usable is the server failing, not the caller."""
    import httpx

    def handler(request):
        return httpx.Response(200, json={"model": "nomic-embed-text"})

    embedder = OllamaEmbedder(transport=_transport(handler), backoff=0.0)

    with pytest.raises(EmbedderUnavailable):
        embedder.embed(["anything"])
