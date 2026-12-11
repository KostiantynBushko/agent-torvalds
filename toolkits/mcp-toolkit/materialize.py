"""
The tools of a server, as the tools of the agent.

A server describes its tools in the language of the protocol: a name,
a description, a JSON Schema.  The model asks in the language of the
task: *tasks*, *projects*, *deadlines*.  The retriever of the agent
searches the name and the description of a tool, so a tool whose
description talks about *toolsets* and *schemas* is invisible to a
question about the tasks.

This module is the bridge.  It does four things, and the measurement
of the investigation says each of them is needed:

* **The name is prefixed, never rewritten.**  The name of a tool of the
  server is kept, and the name of the server is put in front of it.
  A prefix does not remove the words the retriever looks for; a
  rewrite would.
* **The hint of the server is prepended to the description.**  One
  sentence of configuration bridges the two vocabularies for every
  tool of the server at once.
* **The schema of the server is the schema of the tool.**  It is
  handed over unchanged, so the model sees the arguments the server
  expects.
* **The answer of the server is flattened into a string.**  The answer
  is a list of blocks; the model reads text.

The collisions are checked **after** the sanitizing and not before:
the names of the servers carry dots and slashes, and two names that
differ only in a dot become one name once they are sanitized - and
the second of the two would be unreachable.

Category: Infrastructure / MCP
Retriever Keywords: mcp, materialize, tool, name, prefix, hint,
                    description, schema, collision, sanitize
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .server import McpServer

logger = logging.getLogger(__name__)

__all__ = [
    "MaterializedTool",
    "TOOL_NAME_PREFIX",
    "materialize_tools",
    "sanitize_name",
    "tool_name",
]

#: The characters a name of a tool of a model may carry.
#:
#: The same rule the framework of the agent applies when it builds the
#: payload of the model: ``^[a-zA-Z0-9_-]+$``.
_ALLOWED = re.compile(r"[^a-zA-Z0-9_-]")

#: The prefix every tool of a server carries.
_PREFIX = "mcp"

#: The prefix of the name of every tool of a server, as the agent sees it.
#:
#: It is the mark of a tool of a server: the name of the server and the
#: name of the tool follow it.  The agent reads it to tell a tool of a
#: server from a tool of the agent.
TOOL_NAME_PREFIX = f"{_PREFIX}__"


def sanitize_name(name: str) -> str:
    """The name of a tool after the sanitizing.

    The rule is the one the framework of the agent applies when it
    builds the payload of the model: every character that is not a
    letter, a digit, an underscore or a dash becomes an underscore.

    Args:
        name: The name before the sanitizing.

    Returns:
        The name after the sanitizing.
    """
    return _ALLOWED.sub("_", name)


def tool_name(server: str, name: str) -> str:
    """The name a tool of a server carries in the agent.

    The name of the server is put in front of the name of the tool, and
    the name of the tool is kept as it is.  The prefix is what tells
    two servers apart; the words of the tool are what the retriever
    looks for, and they survive the prefix.

    Args:
        server: The name of the server.
        name: The name of the tool, as the server gives it.

    Returns:
        The name of the tool in the agent.
    """
    return f"{TOOL_NAME_PREFIX}{server}__{name}"


@dataclass
class MaterializedTool:
    """One tool of a server, ready to become a tool of the agent.

    Attributes:
        name: The name the tool carries in the agent.
        description: The description the model reads.
        model: The model of the arguments, built from the schema of the
            server.
        fn: The function the agent calls.
    """

    name: str
    description: str
    model: Any
    fn: Callable[..., Any]


def _unique_names(
    server: str,
    names: List[str],
) -> Dict[str, str]:
    """The name of every tool of a server, without a collision.

    The names are checked **after** the sanitizing, because that is
    where the collision happens: ``TaskToolset.CreateTask`` and
    ``TaskToolset_CreateTask`` are two names of the server and one
    name of the model, and the second of the two would be unreachable.

    The name that loses the collision gets a number at its end.  The
    number keeps the words of the name, so the retriever still finds
    the tool.

    Args:
        server: The name of the server.
        names: The names of the tools, as the server gives them.

    Returns:
        The name of every tool, mapped to the name it carries.
    """
    taken: Dict[str, str] = {}
    result: Dict[str, str] = {}

    for raw in names:
        candidate = tool_name(server, raw)
        sanitized = sanitize_name(candidate)

        if sanitized in taken:
            # The name of the tool that lost the collision is kept, so
            # the log says which two tools are the pair.
            loser = taken[sanitized]
            suffix = 2
            while True:
                attempt = f"{candidate}_{suffix}"
                attempt_sanitized = sanitize_name(attempt)
                if attempt_sanitized not in taken:
                    candidate = attempt
                    sanitized = attempt_sanitized
                    break
                suffix += 1
            logger.warning(
                "The MCP server %s has two tools whose names become the "
                "same name of the model (%s and %s); the second one is "
                "called %s.",
                server,
                loser,
                raw,
                candidate,
            )

        taken[sanitized] = raw
        result[raw] = candidate

    return result


def _json_type(schema: Dict[str, Any]) -> Any:
    """The Python type of one property of a JSON Schema.

    The schema of a server is a JSON Schema, and the framework of the
    agent wants a model.  The types of the schema are mapped to the
    types of Python; a type the schema does not name is a string,
    which is what the model can always read.

    Args:
        schema: The schema of the property.

    Returns:
        The Python type of the property.
    """
    kind = schema.get("type")

    if isinstance(kind, list):
        # A type that is a list of types is a union; the first one that
        # is not "null" is the type of the value.
        for candidate in kind:
            if candidate != "null":
                kind = candidate
                break
        else:
            kind = "string"

    if kind == "string":
        return str
    if kind == "integer":
        return int
    if kind == "number":
        return float
    if kind == "boolean":
        return bool
    if kind == "array":
        return list
    if kind == "object":
        return dict
    if kind == "null":
        return type(None)

    return str


def _model_for(
    name: str,
    schema: Dict[str, Any],
) -> Any:
    """A model out of the JSON Schema of a tool.

    The schema of the server is handed over unchanged, so the model
    sees the arguments the server expects - the names, the types, the
    required ones and the descriptions.

    Args:
        name: The name of the model.
        schema: The JSON Schema of the tool.

    Returns:
        The model.
    """
    from pydantic import Field, create_model

    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])

    fields: Dict[str, Any] = {}
    for field_name, field_schema in properties.items():
        if not isinstance(field_schema, dict):
            field_schema = {}
        description = str(field_schema.get("description") or "")
        annotation = _json_type(field_schema)

        if field_name in required:
            fields[field_name] = (annotation, Field(description=description))
        else:
            fields[field_name] = (
                Optional[annotation],
                Field(default=None, description=description),
            )

    model_name = sanitize_name(name) or "McpTool"
    return create_model(model_name, **fields)


def _flatten(result: Dict[str, Any]) -> str:
    """The answer of a tool, as one string.

    The answer of the protocol is a list of blocks - text, an image, a
    resource.  The model reads text, so the text blocks are joined and
    the others are named.

    A tool that fails is a tool that failed: the ``isError`` flag of
    the answer is **not** an exception.  The run goes on, and the model
    is told what the tool said.

    Args:
        result: The answer of the server.

    Returns:
        The answer, as one string.
    """
    content = result.get("content")
    if not isinstance(content, list):
        content = []

    parts: List[str] = []
    for block in content:
        if not isinstance(block, dict):
            parts.append(str(block))
            continue
        kind = block.get("type")
        if kind == "text":
            parts.append(str(block.get("text") or ""))
        elif kind == "image":
            parts.append("[an image the model cannot read]")
        elif kind == "resource":
            resource = block.get("resource") or {}
            uri = resource.get("uri") if isinstance(resource, dict) else None
            parts.append(f"[a resource: {uri or 'unnamed'}]")
        else:
            parts.append(str(block.get("text") or block))

    text = "\n".join(part for part in parts if part)

    if result.get("isError"):
        return f"Error: {text}" if text else "Error: the tool failed."

    return text


def _make_callable(
    server: McpServer,
    name: str,
) -> Callable[..., Any]:
    """The function the agent calls for one tool of a server.

    It is one function for every tool: the name of the tool and the
    server it belongs to are bound to it, and the arguments of the
    model are passed on to the server as they are.

    The call is made in a thread, so a server that takes minutes - a
    build, a report, a long query - does not stop the agent.

    Args:
        server: The server the tool belongs to.
        name: The name of the tool, as the server gives it.

    Returns:
        The function the agent calls.
    """
    import asyncio

    async def call(**kwargs: Any) -> str:
        result = await asyncio.to_thread(server.call_tool, name, kwargs)
        return _flatten(result)

    return call


def materialize_tools(
    server: McpServer,
    tools: List[Dict[str, Any]],
) -> List["MaterializedTool"]:
    """The tools of a server, as the tools of the agent.

    The result is **plain data** - a name, a description, a model and a
    callable - and not a tool of the framework.  The library half of the
    toolkit therefore stays free of the framework, and the adapter
    turns the data into the tools of the agent.

    Args:
        server: The server the tools belong to.
        tools: The tools of the server, in the shape of the protocol.

    Returns:
        The tools of the agent.
    """
    raw_names = [
        str(tool.get("name") or "")
        for tool in tools
        if isinstance(tool, dict) and tool.get("name")
    ]
    names = _unique_names(server.name, raw_names)

    hint = server.description.strip()
    category = f"MCP ({server.name})"

    materialized: List[MaterializedTool] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        raw_name = str(tool.get("name") or "")
        if not raw_name:
            continue

        description = str(tool.get("description") or "").strip()
        if hint:
            description = f"{hint} {description}".strip()
        description = f"{description} Category: {category}".strip()

        schema = tool.get("inputSchema")
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}}

        materialized.append(
            MaterializedTool(
                name=names[raw_name],
                description=description,
                model=_model_for(names[raw_name], schema),
                fn=_make_callable(server, raw_name),
            )
        )

    return materialized
