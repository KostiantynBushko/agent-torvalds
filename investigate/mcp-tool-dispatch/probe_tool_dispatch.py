"""
The probe of the dispatch of a tool of an MCP server.

The model is shown the name of a tool **sanitized** - the framework
replaces every character that is not a letter, a digit, an underscore
or a dash with an underscore.  The agent, on the other hand, resolves a
call by the name of the metadata of the tool.

The two names are the same for a tool whose name is plain, and they are
**not** the same for a tool whose name carries a dot or a slash - the
names the servers really use.

This probe runs a real agent against a real tool with such a name and
reports whether the call reaches the tool.

Run it from the root of the repository:

    python investigate/mcp-tool-dispatch/probe_tool_dispatch.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from llama_index.core.agent.workflow import FunctionAgent  # noqa: E402
from llama_index.core.base.llms.types import ToolCallBlock  # noqa: E402
from llama_index.core.llms.mock import MockFunctionCallingLLM  # noqa: E402
from llama_index.core.tools import FunctionTool  # noqa: E402
from pydantic import create_model  # noqa: E402

#: The name a server really uses - a dot in it, as the servers of the
#: wild use.
RAW_NAME = "TaskToolset.CreateTask"

#: The name the agent resolves a call by.
METADATA_NAME = "mcp__example__TaskToolset.CreateTask"

CALLS: list[str] = []


def make_tool() -> FunctionTool:
    """A tool of a server, with the name the server gives it."""
    schema = create_model("CreateTaskArgs", title=(str, ...))
    return FunctionTool.from_defaults(
        fn=lambda title: CALLS.append(title) or f"created {title}",
        name=METADATA_NAME,
        description="Creates a task in a project.",
        fn_schema=schema,
    )


async def run() -> int:
    """Run the agent and report whether the call reached the tool."""
    tool = make_tool()

    shown = tool.metadata.to_openai_tool()["function"]["name"]
    print("the name the model is shown :", shown)
    print("the name the agent resolves :", tool.metadata.name)
    print("the two are the same        :", shown == tool.metadata.name)
    print()

    llm = MockFunctionCallingLLM(
        tool_calls=[
            ToolCallBlock(
                tool_name=shown,
                tool_kwargs={"title": "Write the report"},
            )
        ]
    )

    agent = FunctionAgent(tools=[tool], llm=llm, max_iterations=3)

    handler = agent.run(user_msg="Create a task called 'Write the report'.")

    async for event in handler.stream_events():
        kind = getattr(event, "event_type", type(event).__name__)
        if kind == "tool_call":
            print("the agent called            :", event.tool_name)
        if kind == "tool_call_result":
            print("the tool answered           :", event.tool_output.content)
            print("the tool was reached        :", not event.tool_output.is_error)

    print()
    print("the tool ran                :", CALLS)

    reached = bool(CALLS)
    print()
    print(
        "VERDICT: the call reaches the tool"
        if reached
        else "VERDICT: the call does NOT reach the tool"
    )
    return 0 if reached else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
