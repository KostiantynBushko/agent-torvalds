# Project RAG Toolkit

The retrieval of the agent's **own project**, as two tools.

The engine is the `RAG/` package at the root of this repository: it builds an
index of the project's code and documentation and answers a question with the
chunks nearest to it.  This toolkit is the adapter that gives the agent those
two calls, and the boundary that turns every one of the engine's failures into
a sentence instead of an exception.

> **Not collected by the agent yet.**  The three places the agent gathers its
> tools — `agent-torvalds.py`, `agent_tool_retriever.py` and
> `agent_tool_selection.py` — do not import this toolkit, by decision of the
> change that added it: the engine and this adapter are a module of their own for
> now, reached through `python -m RAG` and the two calls below, made directly.
> The switch and the boundary are built and tested, so connecting it is an import
> in three places rather than a design.

```bash
python -m RAG build            # once, and after the project changes a lot
export TORVALDS_PROJECT_INDEX=true
```

Without the second line the agent is given **no tool at all** and behaves
exactly as it did before this toolkit existed.

## The two tools

| tool | arguments | returns | budget |
|---|---|---|---|
| `search_project` | `query`, `k=3` | the chunks, each headed by `path:first-last`, with its text | ~750 tokens at k=3 |
| `project_index_status` | — | whether there is an index, what it holds, when it was built, which files moved | ≤ 150 tokens |

`search_project` returns **locations and text**, never a synthesized answer: the
model reads the chunk, and reads the file when the chunk is not enough.  A
retriever that writes prose is a retriever whose mistakes cannot be checked
against the source.

A search over an index that is behind the project **still answers**, and says by
how many files it is behind.  That is the useful default for a conversation;
`ProjectIndex.search(strict=True)` of the engine remains the caller that
refuses, and it is the one the command line uses.

## Settings

Two variables belong to this toolkit.  Everything else is the engine's, and is
read once, by the engine.

| variable | default | meaning |
|---|---|---|
| `TORVALDS_PROJECT_INDEX` | `false` | whether the agent is given the RAG at all |
| `TORVALDS_PROJECT_INDEX_WARM` | `true` | whether an index that already exists is brought up to date when the agent starts |

The engine's own variables apply as they are documented in
`docs/proposals/rag-module.md` §7.1 — `TORVALDS_RAG_CHUNK_CHARS`,
`TORVALDS_RAG_OVERLAP_CHARS`, `TORVALDS_RAG_TOP_K`, `TORVALDS_RAG_EXCLUDE`,
`TORVALDS_RAG_INDEX_DIR`, `TORVALDS_RAG_EMBEDDER`, `TORVALDS_RAG_EMBED_MODEL`,
`TORVALDS_OLLAMA_HOST`.

The older `docs/proposals/project-aware-agent.md` names four variables for this
layer.  Three of them are the engine's under another name, and the engine's name
is the one that is read:

| the proposal | in force | why |
|---|---|---|
| `TORVALDS_PROJECT_INDEX` | `TORVALDS_PROJECT_INDEX` | the switch is about the agent, and stays |
| `TORVALDS_PROJECT_INDEX_TOP_K` | the `k` argument of the tool, default 3 | one number, in the signature the model reads |
| `TORVALDS_PROJECT_INDEX_CHUNK` | `TORVALDS_RAG_CHUNK_CHARS` | the chunk size is the engine's, and the CLI shares it |
| `TORVALDS_PROJECT_INDEX_EXCLUDE` | `TORVALDS_RAG_EXCLUDE` | the same |

## The two decisions at the start of a session

1. **An index that already exists is brought up to date.**  A build of a project
   that has not changed embeds nothing and takes about a quarter of a second;
   an answer from yesterday's project is a wrong answer that looks right.
2. **The first index is never built at start-up.**  It is thousands of embedding
   calls, and a first run that spends them without being asked is a first run
   that looks broken.  `python -m RAG build` builds it, once.

A change of the chunk size is not warmed either: different chunks are a build
from nothing, and the status says so.

## When it fails

The engine **raises** and never decides that a failure is unimportant
(`docs/proposals/rag-module.md` §9.3).  This toolkit decides: an agent that dies
because an optional knowledge layer is missing is an agent that turned a
knowledge layer into a dependency.  So every typed failure becomes one line of
what happened and one of what to do about it:

| the failure | what the model reads |
|---|---|
| no index was ever built | *there is no index at `.torvalds/.rag/index`. What to do: `python -m RAG build`* |
| the index is stale | the answer, and *the index is behind the project: 3 file(s) have changed…* |
| Ollama is not running | *the embedding model nomic-embed-text is not reachable at `<url>`* |
| the index was built with other settings | *the index cannot be used with these settings: …* |

An **untyped** failure is a defect and is not swallowed: this boundary is for
the failures the engine named, not for bugs.

## Layout

```
toolkits/project-rag-toolkit/
├── __init__.py                    # the public API of the library half
├── settings.py                    # the two switches, and the engine's settings
├── tools.py                       # the two tools, as text — no framework
├── agent_project_rag_toolkit.py   # the LlamaIndex adapter — the only module
│                                  # of the toolkit that imports the framework
├── py.typed
└── tests/
```

Import it through the alias, the way every hyphenated toolkit of this project is
reached:

```python
from toolkits.project_rag_toolkit import ProjectRag, ProjectRagSettings

rag = ProjectRag(ProjectRagSettings.from_env())
print(rag.status())
print(rag.search("how is the context window trimmed"))
```

## Tests

```bash
pytest toolkits/project-rag-toolkit/tests -q
```

Offline: the fixture embedder of the engine, three files, no model, no network,
no database, and every path is a temporary directory.
