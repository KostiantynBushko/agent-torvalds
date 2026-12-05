#!/usr/bin/env python3
"""
The Unreal MCP interface — what it takes to speak it, and what it costs.

Read-only.  It starts a **mock** Unreal MCP server on the loopback
interface, speaks the Streamable HTTP transport to it with a client that
uses nothing but ``httpx``, and prints the numbers.  It writes no file,
changes no configuration, and talks to no service that is not there for
the purpose.  Run it as often as the reader likes — the numbers in
``INVESTIGATION_REPORT.md`` are the numbers it prints.

What it measures
----------------

1. **The handshake** — the round trips and the bytes of the initialization,
   and what the server tells the client about itself.
2. **The tools** — what the server offers, and what the model would pay
   for it in the prompt.
3. **The three designs** — the fixed cost of each of them, and the number
   of turns it takes to reach the editor.
4. **The retriever** — whether the agent's own retriever finds the Unreal
   tools for an Unreal question.
5. **The posture** — the origin check, the absence of authentication, and
   the one-call-at-a-time rule.

The mock is a **model** of the server of Epic Games, built from the
documentation of the plugin ("Unreal MCP in Unreal Editor", Unreal Engine
5.9).  The catalog of the toolsets is a model too: the real one is larger.
The probe therefore prints the **per-tool** cost as well as the total, so
that the reader can scale the numbers to the real catalog.

Usage::

    .venv/bin/python investigate/unreal-mcp-interface/probe_unreal_mcp_costs.py

Category: Infrastructure
Retriever Keywords: unreal, mcp, editor, probe, context, transport
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import httpx  # noqa: E402

from components.context_guard import context_budget  # noqa: E402
from components.tokens import count_tokens_of  # noqa: E402

#: The context window of the model of the operator (local, Ollama).
CONTEXT_WINDOW = 8192

#: The protocol version the client offers, and the one the server answers.
PROTOCOL_VERSION = "2025-06-18"

#: The endpoint of the server of the plugin, as the documentation names it.
DEFAULT_URL = "http://127.0.0.1:8000/mcp"

#: The origins the server accepts, as the documentation names them.
ALLOWED_ORIGINS = ("localhost", "127.0.0.1", "[::1]")


def tokens(text: str) -> int:
    """The number of tokens of a text, with the tokenizer of the agent."""
    return count_tokens_of(text)[0]


# ---------------------------------------------------------------------------
# The catalog — a model of the toolsets of the plugin
# ---------------------------------------------------------------------------

def _tool(
    name: str,
    description: str,
    properties: Optional[Dict[str, Any]] = None,
    required: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build one tool of a toolset, in the shape of the MCP protocol."""
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": required or [],
        },
    }


#: The toolsets of the plugin, as the documentation names them.  The names
#: are qualified the way the documentation qualifies them: a C++ toolset is
#: ``<Plugin>.<Class>`` without the ``U`` prefix.
TOOLSETS: List[Dict[str, Any]] = [
    {
        "name": "EditorToolset.EditorAppToolset",
        "description": "The editor itself: its state, its version, and the way to close it.",
        "tools": [
            _tool("GetEditorState", "Returns the state of the editor: the level, the play state and the dirty flag.",
                  {"include_dirty": {"type": "boolean", "description": "Whether the dirty flag is part of the answer."}}),
            _tool("ExitEditor", "Closes the editor. The clients have to reconnect afterwards.",
                  {"discard_unsaved_changes": {"type": "boolean", "description": "Whether the unsaved changes are thrown away."}},
                  ["discard_unsaved_changes"]),
            _tool("GetEngineVersion", "Returns the version, the branch and the changelist of the engine."),
        ],
    },
    {
        "name": "EditorToolset.ObjectToolset",
        "description": "The objects of the editor: the selection, the properties, the assets.",
        "tools": [
            _tool("GetSelectedObjects", "Returns the objects that are selected in the editor."),
            _tool("SetObjectProperty", "Sets a property of an object.",
                  {"object": {"type": "string", "description": "The path of the object."},
                   "property": {"type": "string", "description": "The name of the property."},
                   "value": {"type": "string", "description": "The new value, as a string."}},
                  ["object", "property", "value"]),
            _tool("FindAssets", "Finds the assets of the project by their path and their type.",
                  {"path": {"type": "string", "description": "The path of the folder to search."},
                   "class": {"type": "string", "description": "The class of the asset."},
                   "recursive": {"type": "boolean", "description": "Whether the folders below are searched too."}}),
        ],
    },
    {
        "name": "ActorToolset",
        "description": "The actors of a level: spawning them, moving them, deleting them.",
        "tools": [
            _tool("SpawnActor", "Spawns an actor of a class in a level.",
                  {"class": {"type": "string", "description": "The class of the actor."},
                   "location": {"type": "array", "items": {"type": "number"}, "description": "The location of the actor."},
                   "rotation": {"type": "array", "items": {"type": "number"}, "description": "The rotation of the actor."},
                   "name": {"type": "string", "description": "The name of the actor."}},
                  ["class"]),
            _tool("DeleteActor", "Deletes an actor from the level.",
                  {"actor": {"type": "string", "description": "The name of the actor."}},
                  ["actor"]),
            _tool("SetActorTransform", "Moves an actor.",
                  {"actor": {"type": "string", "description": "The name of the actor."},
                   "location": {"type": "array", "items": {"type": "number"}, "description": "The new location."},
                   "snap_to_ground": {"type": "boolean", "description": "Whether the actor is put on the ground."}},
                  ["actor", "location"]),
            _tool("GetActorTransform", "Returns the transform of an actor.",
                  {"actor": {"type": "string", "description": "The name of the actor."}},
                  ["actor"]),
            _tool("ListActors", "Returns the actors of the level, with their classes.",
                  {"class_filter": {"type": "string", "description": "Only the actors of this class."},
                   "limit": {"type": "integer", "description": "The most actors that are returned."}}),
        ],
    },
    {
        "name": "BlueprintToolset",
        "description": "The blueprints: creating them, their variables, their graphs, their compilation.",
        "tools": [
            _tool("CreateBlueprint", "Creates a blueprint of a parent class.",
                  {"name": {"type": "string", "description": "The name of the blueprint."},
                   "parent_class": {"type": "string", "description": "The class the blueprint derives from."},
                   "folder": {"type": "string", "description": "The folder of the content."}},
                  ["name", "parent_class"]),
            _tool("AddBlueprintVariable", "Adds a variable to a blueprint.",
                  {"blueprint": {"type": "string", "description": "The name of the blueprint."},
                   "name": {"type": "string", "description": "The name of the variable."},
                   "type": {"type": "string", "description": "The type of the variable."}},
                  ["blueprint", "name", "type"]),
            _tool("AddBlueprintFunction", "Adds a function to a blueprint.",
                  {"blueprint": {"type": "string", "description": "The name of the blueprint."},
                   "name": {"type": "string", "description": "The name of the function."},
                   "inputs": {"type": "array", "items": {"type": "string"}, "description": "The types of the arguments."},
                   "return_type": {"type": "string", "description": "The type of the answer."}},
                  ["blueprint", "name"]),
            _tool("CompileBlueprint", "Compiles a blueprint and returns the errors.",
                  {"blueprint": {"type": "string", "description": "The name of the blueprint."}},
                  ["blueprint"]),
            _tool("ListBlueprints", "Returns the blueprints of the project.",
                  {"folder": {"type": "string", "description": "The folder of the content."}}),
        ],
    },
    {
        "name": "WidgetBlueprintToolset",
        "description": "The widget blueprints: their hierarchy, their designer, their bindings.",
        "tools": [
            _tool("CreateWidgetBlueprint", "Creates a widget blueprint.",
                  {"name": {"type": "string", "description": "The name of the widget."},
                   "parent_class": {"type": "string", "description": "The class the widget derives from."}},
                  ["name"]),
            _tool("AddWidget", "Adds a widget to the hierarchy of a widget blueprint.",
                  {"blueprint": {"type": "string", "description": "The name of the widget blueprint."},
                   "class": {"type": "string", "description": "The class of the widget."},
                   "parent": {"type": "string", "description": "The widget the new one is put into."}},
                  ["blueprint", "class"]),
            _tool("ListWidgets", "Returns the widget blueprints of the project."),
        ],
    },
    {
        "name": "MaterialToolset",
        "description": "The materials: creating them, their parameters, their instances.",
        "tools": [
            _tool("CreateMaterial", "Creates a material.",
                  {"name": {"type": "string", "description": "The name of the material."},
                   "folder": {"type": "string", "description": "The folder of the content."}},
                  ["name"]),
            _tool("SetMaterialParameter", "Sets a parameter of a material.",
                  {"material": {"type": "string", "description": "The name of the material."},
                   "parameter": {"type": "string", "description": "The name of the parameter."},
                   "value": {"type": "string", "description": "The new value."}},
                  ["material", "parameter", "value"]),
            _tool("CreateMaterialInstance", "Creates an instance of a material.",
                  {"name": {"type": "string", "description": "The name of the instance."},
                   "parent": {"type": "string", "description": "The material of the instance."}},
                  ["name", "parent"]),
            _tool("ListMaterials", "Returns the materials of the project."),
        ],
    },
    {
        "name": "MetaSoundToolset",
        "description": "The MetaSounds: their graphs, their nodes, their parameters.",
        "tools": [
            _tool("CreateMetaSound", "Creates a MetaSound.",
                  {"name": {"type": "string", "description": "The name of the MetaSound."},
                   "folder": {"type": "string", "description": "The folder of the content."}},
                  ["name"]),
            _tool("AddMetaSoundNode", "Adds a node to the graph of a MetaSound.",
                  {"metasound": {"type": "string", "description": "The name of the MetaSound."},
                   "node_class": {"type": "string", "description": "The class of the node."},
                   "position": {"type": "array", "items": {"type": "number"}, "description": "The place of the node."}},
                  ["metasound", "node_class"]),
            _tool("ListMetaSounds", "Returns the MetaSounds of the project."),
        ],
    },
    {
        "name": "NiagaraToolset",
        "description": "The Niagara systems: their emitters, their parameters, their modules.",
        "tools": [
            _tool("CreateNiagaraSystem", "Creates a Niagara system.",
                  {"name": {"type": "string", "description": "The name of the system."}},
                  ["name"]),
            _tool("AddNiagaraEmitter", "Adds an emitter to a Niagara system.",
                  {"system": {"type": "string", "description": "The name of the system."},
                   "emitter": {"type": "string", "description": "The template of the emitter."}},
                  ["system"]),
            _tool("SetNiagaraParameter", "Sets a parameter of a Niagara system.",
                  {"system": {"type": "string", "description": "The name of the system."},
                   "parameter": {"type": "string", "description": "The name of the parameter."},
                   "value": {"type": "string", "description": "The new value."}},
                  ["system", "parameter", "value"]),
            _tool("ListNiagaraSystems", "Returns the Niagara systems of the project."),
        ],
    },
    {
        "name": "PCGToolset",
        "description": "The PCG graphs: their nodes, their parameters, their generation.",
        "tools": [
            _tool("CreatePCGGraph", "Creates a PCG graph.",
                  {"name": {"type": "string", "description": "The name of the graph."}},
                  ["name"]),
            _tool("AddPCGNode", "Adds a node to a PCG graph.",
                  {"graph": {"type": "string", "description": "The name of the graph."},
                   "node_class": {"type": "string", "description": "The class of the node."}},
                  ["graph", "node_class"]),
            _tool("ListPCGAssets", "Returns the PCG assets of the project."),
        ],
    },
    {
        "name": "SequencerToolset",
        "description": "The level sequences: their tracks, their sections, their cuts.",
        "tools": [
            _tool("CreateLevelSequence", "Creates a level sequence.",
                  {"name": {"type": "string", "description": "The name of the sequence."},
                   "level": {"type": "string", "description": "The level of the sequence."}},
                  ["name"]),
            _tool("AddSequencerTrack", "Adds a track to a level sequence.",
                  {"sequence": {"type": "string", "description": "The name of the sequence."},
                   "actor": {"type": "string", "description": "The actor of the track."},
                   "property": {"type": "string", "description": "The property of the track."}},
                  ["sequence", "actor"]),
            _tool("ListSequences", "Returns the level sequences of the project."),
        ],
    },
    {
        "name": "SlateToolset",
        "description": "The Slate widgets: the tree of the editor, the state of a widget.",
        "tools": [
            _tool("InspectSlateWidgets", "Returns the widgets of the editor, with their type and their text.",
                  {"path": {"type": "string", "description": "The path of the widget to start at."},
                   "depth": {"type": "integer", "description": "How deep the tree is walked."}}),
            _tool("GetWidgetState", "Returns the state of one widget.",
                  {"path": {"type": "string", "description": "The path of the widget."}},
                  ["path"]),
        ],
    },
    {
        "name": "AutomationToolset",
        "description": "The automation tests: the list of them, and the run of them.",
        "tools": [
            _tool("ListAutomationTests", "Returns the automation tests of the project.",
                  {"filter": {"type": "string", "description": "The part of the name to look for."}}),
            _tool("RunAutomationTests", "Runs the automation tests and returns the report.",
                  {"tests": {"type": "array", "items": {"type": "string"}, "description": "The tests to run."},
                   "report_path": {"type": "string", "description": "Where the report is written."}}),
        ],
    },
    {
        "name": "ProfilingToolset",
        "description": "The profilers: the CPU, the GPU, the memory, the frames.",
        "tools": [
            _tool("StartProfile", "Starts a profiling session.",
                  {"session": {"type": "string", "description": "The name of the session."},
                   "categories": {"type": "array", "items": {"type": "string"}, "description": "The categories to record."}},
                  ["session"]),
            _tool("StopProfile", "Stops a profiling session and returns the path of the capture.",
                  {"session": {"type": "string", "description": "The name of the session."}},
                  ["session"]),
            _tool("GetProfileStats", "Returns the statistics of the last session.",
                  {"session": {"type": "string", "description": "The name of the session."}}),
        ],
    },
    {
        "name": "AgentSkillToolset",
        "description": "The agent skills of the editor: the ones that are there, and the ones that are written.",
        "tools": [
            _tool("GetSkills", "Returns the skills of the editor, with their instructions.",
                  {"key": {"type": "string", "description": "The key of one skill."}}),
            _tool("CreateSkill", "Creates a skill.",
                  {"name": {"type": "string", "description": "The name of the skill."},
                   "description": {"type": "string", "description": "When the skill is used."},
                   "instructions": {"type": "string", "description": "The body of the skill."}},
                  ["name", "description", "instructions"]),
            _tool("UpdateSkill", "Changes a skill.",
                  {"key": {"type": "string", "description": "The key of the skill."},
                   "instructions": {"type": "string", "description": "The new body of the skill."}},
                  ["key", "instructions"]),
        ],
    },
]


def all_tools() -> List[Dict[str, Any]]:
    """Return every tool of the catalog, with the qualified name."""
    tools: List[Dict[str, Any]] = []
    for toolset in TOOLSETS:
        for tool in toolset["tools"]:
            qualified = dict(tool)
            qualified["name"] = f"{toolset['name']}.{tool['name']}"
            qualified["toolset"] = toolset["name"]
            tools.append(qualified)
    return tools


#: The four meta-tools of the tool-search mode, as the documentation names
#: them.  ``tools/list`` returns these and nothing else when the plugin
#: runs with ``bEnableToolSearch = true`` — the default.
META_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_toolsets",
        "description": "Returns the available toolset names and descriptions.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "describe_toolsets",
        "description": (
            "Returns the tools of one or more named toolsets, with each tool's name, "
            "description, and annotations. To include input and output schemas, pass "
            "include_schemas: true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "toolsets": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The names of the toolsets to describe.",
                },
                "include_schemas": {
                    "type": "boolean",
                    "description": "Whether the input and output schemas are part of the answer.",
                },
            },
            "required": ["toolsets"],
        },
    },
    {
        "name": "describe_tools",
        "description": (
            "Returns complete schemas for specific tools, named as Toolset.Tool (or a bare "
            "name for a top-level tool). Returns an error for each unknown name."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The names of the tools to describe.",
                },
                "include_schemas": {
                    "type": "boolean",
                    "description": "Whether the input and output schemas are part of the answer.",
                },
            },
            "required": ["tools"],
        },
    },
    {
        "name": "call_tool",
        "description": (
            "Calls a toolset's tool with the supplied arguments and returns the result on the "
            "same turn. If no toolset name is given, calls a top-level MCP tool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "toolset": {"type": "string", "description": "The name of the toolset."},
                "tool": {"type": "string", "description": "The name of the tool."},
                "arguments": {"type": "object", "description": "The arguments of the tool."},
            },
            "required": ["tool"],
        },
    },
]


#: The four tools of the **agent**, named after the editor they reach.  The
#: descriptions are the ones the agent would write: they name the editor and
#: what it does, because the retriever of the agent searches the descriptions.
AGENT_SIDE_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "unreal_list_toolsets",
        "description": (
            "The toolsets of the Unreal Editor: the actors of a level, the blueprints, the "
            "materials, the widget blueprints, the MetaSounds, the Niagara systems, the PCG "
            "graphs, the level sequences, the Slate widgets, the automation tests and the "
            "profilers. Use it to find the tools of the Unreal Editor."
        ),
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "unreal_describe_toolsets",
        "description": (
            "The tools of the named toolsets of the Unreal Editor, with their names, their "
            "descriptions and their annotations. Pass include_schemas to get the arguments of "
            "the tools of the editor."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "toolsets": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The names of the toolsets of the editor.",
                },
                "include_schemas": {
                    "type": "boolean",
                    "description": "Whether the arguments of the tools are part of the answer.",
                },
            },
            "required": ["toolsets"],
        },
    },
    {
        "name": "unreal_describe_tools",
        "description": (
            "The complete schema of the named tools of the Unreal Editor, named as "
            "Toolset.Tool. Use it to learn what a tool of the editor takes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The names of the tools of the editor.",
                },
                "include_schemas": {
                    "type": "boolean",
                    "description": "Whether the arguments of the tools are part of the answer.",
                },
            },
            "required": ["tools"],
        },
    },
    {
        "name": "unreal_call_tool",
        "description": (
            "Calls a tool of the Unreal Editor and returns the result: spawn an actor, move "
            "an actor, create a blueprint, compile a blueprint, set a material parameter, add a "
            "widget, run an automation test, start a profiling session."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "toolset": {"type": "string", "description": "The name of the toolset of the editor."},
                "tool": {"type": "string", "description": "The name of the tool of the editor."},
                "arguments": {"type": "object", "description": "The arguments of the tool."},
            },
            "required": ["tool"],
        },
    },
]


# ---------------------------------------------------------------------------
# The mock server — a model of the server of the plugin
# ---------------------------------------------------------------------------

class _State:
    """The state the mock server keeps between the requests."""

    def __init__(self, tool_search: bool = True) -> None:
        self.tool_search = tool_search
        self.sessions: set[str] = set()
        self.in_flight = 0
        self.lock = threading.Lock()
        self.rejected_overlap = 0


class _Handler(BaseHTTPRequestHandler):
    """The handler of the mock server."""

    protocol_version = "HTTP/1.1"
    state: _State  # set by the factory below

    # -- the plumbing ------------------------------------------------------

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        """Keep the output of the probe clean."""

    def _send(self, code: int, payload: Optional[Dict[str, Any]], headers: Optional[Dict[str, str]] = None) -> None:
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(code)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _error(self, code: int, message: str, request_id: Any = None) -> None:
        self._send(code, {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32000, "message": message}})

    # -- the transport -----------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        """The mock offers no SSE stream, so the spec says 405."""
        self._error(405, "Method Not Allowed: this server offers no SSE stream.")

    def do_DELETE(self) -> None:  # noqa: N802
        """The session is closed."""
        session = self.headers.get("Mcp-Session-Id")
        with self.state.lock:
            self.state.sessions.discard(session or "")
        self._send(200, None)

    def do_POST(self) -> None:  # noqa: N802
        """One JSON-RPC message per POST, as the spec says."""
        if self.path != "/mcp":
            self._error(404, "Not Found: the MCP endpoint is /mcp.")
            return

        origin = self.headers.get("Origin")
        if origin is not None and not self._origin_allowed(origin):
            self._error(403, f"Forbidden: the origin {origin} is not on the allow-list.")
            return

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            message = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._error(400, "Bad Request: the body is not JSON.")
            return

        if "id" not in message:
            # A notification: the spec says 202 Accepted with no body.
            self._send(202, None)
            return

        request_id = message.get("id")
        method = message.get("method")
        params = message.get("params") or {}

        if method == "initialize":
            self._initialize(request_id)
            return

        session = self.headers.get("Mcp-Session-Id")
        if session not in self.state.sessions:
            self._error(400, "Bad Request: the session is unknown, initialize again.")
            return

        version = self.headers.get("MCP-Protocol-Version")
        if version is not None and version != PROTOCOL_VERSION:
            self._error(400, f"Bad Request: the protocol version {version} is not supported.")
            return

        if method == "tools/list":
            self._tools_list(request_id)
            return
        if method == "tools/call":
            self._tools_call(request_id, params)
            return
        if method == "ping":
            self._send(200, {"jsonrpc": "2.0", "id": request_id, "result": {}})
            return

        self._error(404, f"Method not found: {method}", request_id)

    def _origin_allowed(self, origin: str) -> bool:
        """The allow-list of the documentation: localhost, 127.0.0.1 and [::1]."""
        host = origin.split("://", 1)[-1]
        if host.startswith("["):
            host = host.split("]")[0] + "]"
        else:
            host = host.split(":", 1)[0]
        return host in ALLOWED_ORIGINS

    # -- the methods -------------------------------------------------------

    def _initialize(self, request_id: Any) -> None:
        session = "session-0001"
        with self.state.lock:
            self.state.sessions.add(session)
        result = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": True}},
            "serverInfo": {"name": "unreal-mcp", "version": "5.9.0"},
            "instructions": "The tools of the Unreal Editor. Use list_toolsets to find them.",
            "_meta": {
                "com.epicgames.unrealengine/instance": {
                    "instanceId": "instance-0001",
                    "processId": 4242,
                    "engineVersion": "5.9.0",
                    "branch": "++UE5+Release-5.9",
                    "changelist": 0,
                    "projectName": "MyProject",
                }
            },
        }
        self._send(200, {"jsonrpc": "2.0", "id": request_id, "result": result}, {"Mcp-Session-Id": session})

    def _tools_list(self, request_id: Any) -> None:
        tools = META_TOOLS if self.state.tool_search else all_tools()
        self._send(200, {"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}})

    def _tools_call(self, request_id: Any, params: Dict[str, Any]) -> None:
        name = params.get("name")
        arguments = params.get("arguments") or {}

        with self.state.lock:
            if self.state.in_flight > 0:
                self.state.rejected_overlap += 1
                self._error(409, "Conflict: another tool call is in flight.", request_id)
                return
            self.state.in_flight += 1
        try:
            # The tool call runs on the game thread of the editor, and it
            # takes a moment.  The sleep is what makes the overlap real.
            time.sleep(0.15)
            result = self._dispatch(name, arguments)
        finally:
            with self.state.lock:
                self.state.in_flight -= 1

        if isinstance(result, dict) and "error" in result:
            self._send(200, {"jsonrpc": "2.0", "id": request_id, "result": result})
            return
        self._send(
            200,
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"content": [{"type": "text", "text": json.dumps(result)}], "isError": False},
            },
        )

    def _dispatch(self, name: Optional[str], arguments: Dict[str, Any]) -> Dict[str, Any]:
        """The four meta-tools, and the tools they call."""
        if name == "list_toolsets":
            return {
                "toolsets": [
                    {"name": toolset["name"], "description": toolset["description"]}
                    for toolset in TOOLSETS
                ]
            }

        if name == "describe_toolsets":
            wanted = arguments.get("toolsets") or []
            include = bool(arguments.get("include_schemas"))
            described: List[Dict[str, Any]] = []
            for toolset in TOOLSETS:
                if wanted and toolset["name"] not in wanted:
                    continue
                for tool in toolset["tools"]:
                    entry = {
                        "name": f"{toolset['name']}.{tool['name']}",
                        "description": tool["description"],
                        "annotations": {"accessMode": "Execute"},
                    }
                    if include:
                        entry["inputSchema"] = tool["inputSchema"]
                    described.append(entry)
            return {"tools": described}

        if name == "describe_tools":
            wanted = arguments.get("tools") or []
            include = bool(arguments.get("include_schemas"))
            described = []
            for tool in all_tools():
                if wanted and tool["name"] not in wanted:
                    continue
                entry = {"name": tool["name"], "description": tool["description"]}
                if include:
                    entry["inputSchema"] = tool["inputSchema"]
                described.append(entry)
            return {"tools": described}

        if name == "call_tool":
            toolset_name = arguments.get("toolset")
            tool_name = arguments.get("tool")
            for tool in all_tools():
                if tool["name"] == f"{toolset_name}.{tool_name}" or tool["name"] == tool_name:
                    return {"result": f"{tool['name']} ran with {json.dumps(arguments.get('arguments') or {})}"}
            return {"error": f"Unknown tool: {tool_name}"}

        return {"error": f"Unknown tool: {name}"}


def start_mock_server(tool_search: bool = True) -> Tuple[ThreadingHTTPServer, str, _State]:
    """Start the mock server on the loopback interface, on a free port."""
    state = _State(tool_search=tool_search)
    handler = type("_BoundHandler", (_Handler,), {"state": state})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    return server, f"http://{host}:{port}/mcp", state


# ---------------------------------------------------------------------------
# The client — the Streamable HTTP transport, with httpx and nothing else
# ---------------------------------------------------------------------------

class McpClient:
    """A minimal MCP client over the Streamable HTTP transport.

    It is the part of the integration that the agent would carry: the
    handshake, the session header, the protocol version header, and the
    two calls the agent needs — ``tools/list`` and ``tools/call``.
    """

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        self.url = url
        self.session_id: Optional[str] = None
        self.protocol_version: Optional[str] = None
        self.server_info: Dict[str, Any] = {}
        self.instance: Dict[str, Any] = {}
        self.instructions: str = ""
        self.round_trips = 0
        self.bytes_in = 0
        self.bytes_out = 0
        self._client = httpx.Client(timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        request_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.session_id:
            request_headers["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            request_headers["MCP-Protocol-Version"] = self.protocol_version

        response = self._client.post(self.url, content=body, headers=request_headers)
        self.round_trips += 1
        self.bytes_out += len(body)
        self.bytes_in += len(response.content)
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
        if not response.content:
            return {}
        return response.json()

    def initialize(self) -> Dict[str, Any]:
        """The handshake: initialize, then the notification that follows it."""
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "agent-torvalds", "version": "0.1.0"},
                },
            }
        ).encode("utf-8")
        response = self._client.post(
            self.url,
            content=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        self.round_trips += 1
        self.bytes_out += len(body)
        self.bytes_in += len(response.content)
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
        # The session id is a header of the response, not a field of the body.
        self.session_id = response.headers.get("Mcp-Session-Id")
        result = response.json().get("result", {})
        self.protocol_version = result.get("protocolVersion")
        self.server_info = result.get("serverInfo", {})
        self.instructions = result.get("instructions", "")
        self.instance = result.get("_meta", {}).get("com.epicgames.unrealengine/instance", {})
        # The notification that closes the initialization.
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def list_tools(self) -> List[Dict[str, Any]]:
        """The tools of the server."""
        response = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        return response.get("result", {}).get("tools", [])

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """One tool call."""
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )
        return response.get("result", {})


# ---------------------------------------------------------------------------
# The measurement of the prompt
# ---------------------------------------------------------------------------

def _json_schema_to_model(name: str, schema: Dict[str, Any]):
    """Build a pydantic model out of a JSON schema, the way a tool needs it."""
    from pydantic import Field, create_model

    types = {
        "string": str,
        "number": float,
        "integer": int,
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    fields = {}
    for field_name, field_schema in properties.items():
        field_type = types.get(field_schema.get("type", "string"), str)
        description = field_schema.get("description", "")
        if field_name in required:
            fields[field_name] = (field_type, Field(description=description))
        else:
            fields[field_name] = (Optional[field_type], Field(default=None, description=description))
    return create_model(name, **fields)


def tool_payload(tool: Dict[str, Any]) -> Dict[str, Any]:
    """The payload of a tool, in the shape the model is sent."""
    from llama_index.core.tools import FunctionTool

    schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
    model = _json_schema_to_model(tool["name"].replace(".", "_"), schema)
    fn_tool = FunctionTool.from_defaults(
        fn=lambda **kwargs: None,
        name=tool["name"],
        description=tool.get("description", ""),
        fn_schema=model,
    )
    return {
        "type": "function",
        "function": {
            "name": fn_tool.metadata.name,
            "description": fn_tool.metadata.description,
            "parameters": fn_tool.metadata.get_parameters_dict(),
        },
    }


def payload_tokens(tools: List[Dict[str, Any]]) -> int:
    """The tokens of the tool schemas, as the model is sent them."""
    payload = [tool_payload(tool) for tool in tools]
    return tokens(json.dumps(payload))


def result_tokens(result: Dict[str, Any]) -> int:
    """The tokens of a tool result, as it lands in the conversation."""
    content = result.get("content") or []
    text = "".join(part.get("text", "") for part in content)
    return tokens(text)


def _as_mcp(tool: Any) -> Dict[str, Any]:
    """Turn a tool of the agent into the shape of the MCP protocol."""
    return {
        "name": tool.metadata.name,
        "description": tool.metadata.description or "",
        "inputSchema": tool.metadata.get_parameters_dict(),
    }


def _as_function_tool(tool: Dict[str, Any]) -> Any:
    """Turn a tool of the MCP protocol into a tool of the agent."""
    from llama_index.core.tools import FunctionTool

    schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
    model = _json_schema_to_model(tool["name"].replace(".", "_"), schema)
    return FunctionTool.from_defaults(
        fn=lambda **kwargs: None,
        name=tool["name"],
        description=tool.get("description", ""),
        fn_schema=model,
    )


# ---------------------------------------------------------------------------
# The report of the probe
# ---------------------------------------------------------------------------

def _rule(title: str) -> None:
    print()
    print("=" * 78)
    print(title)
    print("=" * 78)


def _line(label: str, value: Any) -> None:
    print(f"  {label:<44} {value}")


def measure_handshake(client: McpClient) -> None:
    """1. The handshake."""
    _rule("1. The handshake — the Streamable HTTP transport")
    result = client.initialize()
    _line("the endpoint", client.url)
    _line("the protocol version", client.protocol_version)
    _line("the server", json.dumps(client.server_info))
    _line("the session id", client.session_id)
    _line("the instance", json.dumps(client.instance))
    _line("the instructions", client.instructions)
    _line("the round trips of the handshake", client.round_trips)
    _line("the bytes in", client.bytes_in)
    _line("the bytes out", client.bytes_out)


def measure_tools(client: McpClient, meta: List[Dict[str, Any]]) -> None:
    """2. The tools."""
    _rule("2. The tools — what the server offers")
    _line("the tools of tools/list", len(meta))
    for tool in meta:
        _line(f"  {tool['name']}", f"{tokens(tool.get('description', ''))} tokens of description")
    _line("the tokens of the four schemas", payload_tokens(meta))

    catalog = all_tools()
    _line("the tools of the catalog", len(catalog))
    _line("the toolsets of the catalog", len(TOOLSETS))
    _line("the tokens of every schema", payload_tokens(catalog))
    _line("the tokens of one schema, on average", payload_tokens(catalog) // len(catalog))


def measure_designs(
    client: McpClient,
    meta: List[Dict[str, Any]],
    retrieved: Optional[Dict[str, List[Any]]] = None,
) -> None:
    """3. The three designs."""
    _rule("4. The three designs — the fixed cost and the turns")
    budget = context_budget(CONTEXT_WINDOW)
    _line("the context window", CONTEXT_WINDOW)
    _line("the budget of the prompt", budget)

    catalog = all_tools()

    # Design A — the four meta-tools, and the model discovers the rest.
    fixed_a = payload_tokens(meta)
    listed = client.call_tool("list_toolsets")
    described = client.call_tool(
        "describe_toolsets",
        {"toolsets": ["ActorToolset", "EditorToolset.EditorAppToolset"], "include_schemas": False},
    )
    described_with = client.call_tool(
        "describe_toolsets",
        {"toolsets": ["ActorToolset", "EditorToolset.EditorAppToolset"], "include_schemas": True},
    )
    turns_a = 3
    result_a = result_tokens(listed) + result_tokens(described)

    # Design B — every tool is a tool of the agent, and the model sees them.
    fixed_b = payload_tokens(catalog)
    turns_b = 1
    result_b = 0

    # Design C — every tool is a tool of the agent, and the retriever hands
    # out eight of them per question.  The eight are the ones the retriever
    # really hands out for an Unreal question.
    top_k = 8
    if retrieved:
        unreal_query = "add a point light above the selected actor in the level"
        handed_out = retrieved.get(unreal_query, [])
        fixed_c = payload_tokens([_as_mcp(t) for t in handed_out])
    else:
        fixed_c = payload_tokens(catalog[:top_k])
    turns_c = 1
    result_c = 0

    print()
    print("  design                     fixed cost   turns   the result   the total")
    print("  " + "-" * 74)
    for name, fixed, turns, result in (
        ("A  the four meta-tools", fixed_a, turns_a, result_a),
        ("B  every tool, up front", fixed_b, turns_b, result_b),
        ("C  every tool, retrieved", fixed_c, turns_c, result_c),
    ):
        total = fixed + result
        print(f"  {name:<24} {fixed:>9}   {turns:>5}   {result:>10}   {total:>9}")
    print()
    _line("the share of the budget, design A", f"{fixed_a / budget:.1%}")
    _line("the share of the budget, design B", f"{fixed_b / budget:.1%}")
    _line("the share of the budget, design C", f"{fixed_c / budget:.1%}")
    _line("the room left, design A", budget - fixed_a - result_a)
    _line("the room left, design B", budget - fixed_b - result_b)
    _line("the room left, design C", budget - fixed_c - result_c)

    print()
    print("  the discovery path of design A, in tokens:")
    _line("the answer of list_toolsets", result_tokens(listed))
    _line("the answer of describe_toolsets", result_tokens(described))
    _line("the answer with the schemas", result_tokens(described_with))
    _line("the bytes of the answer of list_toolsets", len(json.dumps(listed)))

    # The catalog of the editor, built once, at the start of the session.
    before = client.round_trips
    catalog_answer = client.call_tool(
        "describe_toolsets",
        {"toolsets": [toolset["name"] for toolset in TOOLSETS], "include_schemas": True},
    )
    _line("the round trips to build the catalog", client.round_trips - before)
    _line("the tokens of the catalog with the schemas", result_tokens(catalog_answer))
    _line("the bytes of the catalog with the schemas", len(json.dumps(catalog_answer)))


def measure_retriever() -> Dict[str, List[Any]]:
    """4. The retriever of the agent."""
    _rule("3. The retriever — does the agent find the Unreal tools?")
    try:
        from agent_tool_retriever import collect_tools
    except Exception as exc:  # noqa: BLE001
        _line("the tools of the agent", f"not available ({exc})")
        return {}

    try:
        own = collect_tools()
    except Exception as exc:  # noqa: BLE001
        _line("the tools of the agent", f"not available ({exc})")
        return {}

    _line("the tools of the agent", len(own))
    _line("the tokens of their schemas", payload_tokens([_as_mcp(t) for t in own]))

    try:
        from llama_index.core import VectorStoreIndex
        from llama_index.core.objects import ObjectIndex
    except Exception as exc:  # noqa: BLE001
        _line("the index", f"not available ({exc})")
        return {}

    queries = (
        "add a point light above the selected actor in the level",
        "create a blueprint for a character and compile it",
        "what actors do I have selected in the editor",
        "read the file of the project and count the lines",
    )

    retrieved: Dict[str, List[Any]] = {}

    for label, extra in (
        ("the four meta-tools of the server, as they are", META_TOOLS),
        ("the four tools of the agent, named after the editor", AGENT_SIDE_TOOLS),
        ("the tools of the editor, materialized as tools of the agent", all_tools()),
    ):
        names = {tool["name"] for tool in extra}
        try:
            # The same index the agent builds: the tools of the agent, the
            # tools of the editor, and the embedding model of the agent.
            index = ObjectIndex.from_objects(
                own + [_as_function_tool(tool) for tool in extra],
                index_cls=VectorStoreIndex,
            )
        except Exception as exc:  # noqa: BLE001
            _line(label, f"the index is not available ({exc})")
            continue

        retriever = index.as_retriever(similarity_top_k=8)
        print()
        _line(label, "")
        for query in queries:
            try:
                found = retriever.retrieve(query)
            except Exception as exc:  # noqa: BLE001
                _line(f"  the query: {query[:44]}", f"not available ({exc})")
                continue
            tool_names = [getattr(t.metadata, "name", "?") for t in found]
            hits = [n for n in tool_names if n in names]
            print()
            print(f"    the query: {query}")
            for name in tool_names:
                marker = "  <- unreal" if name in names else ""
                print(f"        {name}{marker}")
            print(f"        the Unreal tools in the eight: {len(hits)}")
            print(f"        the tokens of the eight schemas: {payload_tokens([_as_mcp(t) for t in found])}")
            if query == queries[0]:
                retrieved[query] = list(found)
    return retrieved


def measure_posture(server: ThreadingHTTPServer, state: _State) -> None:
    """5. The posture of the server."""
    _rule("5. The posture — the origin, the authentication, the overlap")
    host, port = server.server_address[0], server.server_address[1]
    url = f"http://{host}:{port}/mcp"

    # The origin of a page that is not on the allow-list.
    response = httpx.post(
        url,
        content=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Origin": "https://example.invalid",
        },
        timeout=10.0,
    )
    _line("a request from a foreign origin", f"HTTP {response.status_code}")

    # A handshake with no credentials at all: the server asks for none.
    response = httpx.post(
        url,
        content=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}},
            }
        ),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        timeout=10.0,
    )
    _line("a handshake with no credentials", f"HTTP {response.status_code}")

    # The address the server listens on.
    _line("the address of the server", f"{host}:{port}")

    # Two calls that overlap.
    outcomes: List[str] = []
    lock = threading.Lock()

    def call() -> None:
        client = McpClient(url)
        try:
            client.initialize()
            client.call_tool("list_toolsets")
            outcome = "accepted"
        except Exception as exc:  # noqa: BLE001
            outcome = f"rejected ({str(exc)[:70]})"
        finally:
            client.close()
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=call) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    _line("two calls that overlap", ", ".join(sorted(outcomes)))
    _line("the calls the server refused", state.rejected_overlap)


def main() -> int:
    print("The Unreal MCP interface — the transport, the tools, and the cost.")
    print(f"The endpoint of the plugin is {DEFAULT_URL}; the probe uses a mock of it.")

    server, url, state = start_mock_server(tool_search=True)
    client = McpClient(url)
    try:
        measure_handshake(client)
        meta = client.list_tools()
        measure_tools(client, meta)
        retrieved = measure_retriever()
        measure_designs(client, meta, retrieved)
        measure_posture(server, state)
    finally:
        client.close()
        server.shutdown()

    print()
    print("The numbers above are the numbers of the mock.  The catalog is a model")
    print("of the toolsets of the plugin: the per-tool cost is what scales.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
