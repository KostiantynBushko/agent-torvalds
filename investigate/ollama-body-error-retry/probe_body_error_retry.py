#!/usr/bin/env python3
"""Probe: what the agent does with a failure that comes in the body of a 200.

This probe is the evidence of **issue #127** -
<https://github.com/KostiantynBushko/agent-torvalds/issues/127> - the
failure that comes in the body of a 200 and that the retry does not
cover.  The first occurrence of the same failure is **issue #85**.

The probe is **read-only**.  It writes nothing into the repository, it
changes no configuration, and it talks to no server: the model server is
replaced by a fake client that fails the way the real one failed.

It answers three questions:

1. **What does the failure look like?**  The failure of the report came
   in the body of a successful response, and the Ollama client raises it
   without a status code.  What does the agent see?
2. **Is the failure worth sending again?**  The rule of
   ``components/llm_retry.py`` decides, and the decision is made on the
   status and on the class of the failure - never on what the server
   said in the body.
3. **How many times is the request sent?**  Once, or until it works?

Usage::

    .venv/bin/python investigate/ollama-body-error-retry/probe_body_error_retry.py

The probe works on the code as it is: it uses ``components.llm_retry``
when the module is there, and the plain ``Ollama`` LLM when it is not.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from llama_index.core.llms import ChatMessage  # noqa: E402
from llama_index.llms.ollama.base import Ollama  # noqa: E402
from ollama import ResponseError  # noqa: E402

from components.llm_errors import (  # noqa: E402
    describe,
    is_a_connection_failure,
    is_a_timeout,
    status_code_of,
)

#: The failure of the report, exactly as Ollama raised it: the body of
#: a 200 carried an error, and the client raised it with the status it
#: defaults to.
REPORTED = ResponseError(
    "Internal Server Error (ref: 011659c9-ce15-4aa2-8cac-99720f4e7240)"
)

#: A failure of the same shape, of a **local** model: the model wants
#: more memory than the machine has, and it will say so again.
LOCAL = ResponseError("model requires more system memory")

#: The same fault, delivered as an HTTP status instead of in the body.
AS_A_STATUS = ResponseError(
    "Internal Server Error (ref: 011659c9-ce15-4aa2-8cac-99720f4e7240)",
    500,
)

#: A connection that never came about.
NO_CONNECTION = ConnectionError("All connection attempts failed")

#: The context window of the fake model.  It is given, so the LLM does
#: not ask the real server about the model - the probe talks to no
#: server.
CONTEXT_WINDOW = 8192


# ---------------------------------------------------------------------------
# The fake model server
# ---------------------------------------------------------------------------


class FakeAsyncClient:
    """The model server, failing the way the real one failed.

    The real failure is not raised when the request is sent - it is
    raised when the **stream** is read, because that is where the error
    of the body of a 200 is found.  The fake keeps that shape: the
    failure comes out of the iteration, not out of the call.
    """

    def __init__(self, errors):
        self.errors = list(errors)
        self.calls = 0

    async def chat(self, **kwargs):
        self.calls += 1
        error = self.errors.pop(0) if self.errors else None

        async def stream():
            if error is not None:
                raise error
            yield {
                "model": "probe-model",
                "created_at": "2026-12-03T11:22:00Z",
                "message": {"role": "assistant", "content": "the model answered"},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 11,
                "eval_count": 4,
            }

        return stream()


def _llm(client):
    """The LLM of the agent, talking to the fake server."""
    return Ollama(
        model="probe-model",
        base_url="http://localhost:11434",
        context_window=CONTEXT_WINDOW,
        async_client=client,
    )


def _retrying_llm(client):
    """The LLM of the agent, asking again when the server fails."""
    try:
        from components.llm_retry import RetryingOllama
    except ImportError:
        return _llm(client)
    return RetryingOllama(
        model="probe-model",
        base_url="http://localhost:11434",
        context_window=CONTEXT_WINDOW,
        async_client=client,
    )


# ---------------------------------------------------------------------------
# The three questions
# ---------------------------------------------------------------------------


def question_one() -> None:
    """What does the failure look like?"""
    print("=" * 78)
    print("1. WHAT THE FAILURE LOOKS LIKE")
    print("=" * 78)

    print(f"  the failure              : {type(REPORTED).__name__}: {REPORTED}")
    print(f"  the status it carries    : {REPORTED.status_code}")
    print(f"  the status the agent sees: {status_code_of(REPORTED)}")
    print(f"  a connection failure?    : {is_a_connection_failure(REPORTED)}")
    print(f"  a timeout?               : {is_a_timeout(REPORTED)}")
    print()
    print("  what the operator is told:")
    print(f"    {describe(REPORTED)}")


def question_two() -> None:
    """Is the failure worth sending again?"""
    print()
    print("=" * 78)
    print("2. IS THE FAILURE WORTH SENDING AGAIN?")
    print("=" * 78)

    try:
        from components.llm_retry import is_transient
    except ImportError:
        print("  components.llm_retry is not there - there is no retry.")
        return

    failures = (
        ("the failure of the report (in the body of a 200)", REPORTED),
        ("the same fault, delivered as a status", AS_A_STATUS),
        ("a local model that wants more memory", LOCAL),
        ("a connection that never came about", NO_CONNECTION),
    )
    for label, exc in failures:
        verdict = "yes" if is_transient(exc) else "NO"
        print(f"  {label:<45} sent again: {verdict}")


async def question_three() -> None:
    """How many times is the request sent?"""
    print()
    print("=" * 78)
    print("3. HOW MANY TIMES IS THE REQUEST SENT?")
    print("=" * 78)

    for label, error in (
        ("the failure of the report", REPORTED),
        ("the same fault, delivered as a status", AS_A_STATUS),
    ):
        client = FakeAsyncClient([error])
        llm = _retrying_llm(client)
        messages = [ChatMessage(role="user", content="hello")]

        answered = False
        failed = ""
        try:
            stream = await llm.astream_chat(messages)
            async for _ in stream:
                answered = True
        except ResponseError as exc:
            failed = str(exc)

        print()
        print(f"  --- {label} ---")
        if failed:
            print(f"  the request failed         : {failed}")
        print(f"  requests sent to the server: {client.calls}")
        print(f"  the request answered       : {answered}")


async def main() -> int:
    question_one()
    question_two()
    await question_three()
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
