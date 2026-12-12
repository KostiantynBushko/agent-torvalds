"""Read-only probe: replay the prompt that made the model go silent.

The session of the failing run is in the chat store of PostgreSQL.  The
probe rebuilds the prompt of the turn that ended in silence and sends it
to the model server twice:

* once with the window the agent asked for (70,214 tokens) -- the prompt
  is larger than the window, so the server truncates it from the front;
* once with a window that holds the whole prompt -- nothing is cut.

It prints what the model answered in each case.  Nothing is written; the
store is only read.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request

os.environ.setdefault("TORVALDS_PG_HOST", "127.0.0.1")
os.environ.setdefault("TORVALDS_PG_USER", "postgres")
os.environ.setdefault("TORVALDS_PG_PASSWORD", "postgres")

from llama_index.core.base.llms.types import ChatMessage
from sqlalchemy import create_engine, text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from components.context_guard import token_text  # noqa: E402
from components.tokens import get_tokenizer  # noqa: E402

KEY = "chat-custom-698f061f-df3c-4454-8b85-3b2794f430c2-326cb738"
URI = "postgresql://postgres:postgres@127.0.0.1:5432/llama_index_db"
MODEL = os.environ.get("PROBE_MODEL", "richardyoung/qwen3.6-27b-abliterated:Q4_K_M")
HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

#: The window the agent asked for in the failing run (the log line of
#: 13:08:23 on 2026-12-12).
AGENT_WINDOW = 70214


def load() -> list[ChatMessage]:
    engine = create_engine(URI)
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT value FROM chatstore WHERE key = :k"), {"k": KEY}
        ).scalar()
    return [ChatMessage.model_validate(m) for m in row]


def to_ollama(messages: list[ChatMessage]) -> list[dict]:
    """Return the messages in the shape the server expects."""
    out = []
    for message in messages:
        entry = {"role": message.role.value, "content": ""}
        for block in message.blocks or []:
            kind = getattr(block, "block_type", "")
            if kind == "text":
                entry["content"] += block.text
            elif kind == "thinking":
                if block.content:
                    entry["thinking"] = block.content
            elif kind == "tool_call":
                entry.setdefault("tool_calls", []).append(
                    {"function": {"name": block.tool_name, "arguments": block.tool_kwargs}}
                )
        out.append(entry)
    return out


def real_tokens(messages: list[ChatMessage], tokenizer) -> int:
    """The tokens of the prompt as it goes on the wire -- thinking included.

    The thinking and the text are measured separately and then added, so
    the number is the one the investigation report quotes.
    """
    thinking = " ".join(
        (getattr(b, "content", None) or "")
        for m in messages
        for b in (m.blocks or [])
        if getattr(b, "block_type", "") == "thinking"
    )
    text_ = " ".join(
        (getattr(b, "text", None) or "")
        for m in messages
        for b in (m.blocks or [])
        if getattr(b, "block_type", "") == "text"
    )
    return len(tokenizer(thinking)) + len(tokenizer(text_))


def agent_tokens(messages: list[ChatMessage], tokenizer) -> int:
    """The tokens the agent counts -- what ``token_text()`` sees."""
    return len(tokenizer(" ".join(token_text(m) for m in messages)))


def chat(messages: list[dict], num_ctx: int) -> dict:
    body = json.dumps(
        {
            "model": MODEL,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": num_ctx, "temperature": 0.0},
        }
    ).encode()
    request = urllib.request.Request(
        f"{HOST}/api/chat", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=3600) as response:
        return json.load(response)


def main() -> None:
    messages = load()
    tokenizer = get_tokenizer()

    # The prompt of the turn that ended in silence.  The boundaries are
    # the ones that reproduce the token count of the log exactly:
    # 50 messages, 28,739 tokens (the line of 13:17:27).
    end = int(os.environ.get("PROBE_END", "4115"))
    prompt = messages[4065:end]

    counted = agent_tokens(prompt, tokenizer)
    real = real_tokens(prompt, tokenizer)

    print(f"prompt messages        : {len(prompt)}")
    print(f"agent-counted tokens   : {counted:,}")
    print(f"real tokens (wire)     : {real:,}")
    print(f"window the agent asked : {AGENT_WINDOW:,}")
    print(f"overflow               : {real - AGENT_WINDOW:,} tokens")
    print()

    wire = to_ollama(prompt)

    for num_ctx in (AGENT_WINDOW, real + 8192):
        label = "AGENT WINDOW (truncated)" if num_ctx == AGENT_WINDOW else "BIG WINDOW (intact)"
        print(f"--- {label}: num_ctx={num_ctx:,} ---")
        result = chat(wire, num_ctx)
        message = result.get("message", {})
        thinking = message.get("thinking") or ""
        content = message.get("content") or ""
        tool_calls = message.get("tool_calls") or []
        print(f"  thinking chars : {len(thinking):,}")
        print(f"  text chars     : {len(content):,}")
        print(f"  tool calls     : {len(tool_calls)}")
        if thinking:
            print(f"  thinking head  : {thinking[:200]!r}")
        print()


if __name__ == "__main__":
    main()
