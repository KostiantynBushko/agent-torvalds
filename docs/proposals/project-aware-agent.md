# Proposal: a project-aware agent

**Status:** proposed — nothing is implemented.
**Evidence:** [`investigate/project-awareness/INVESTIGATION_REPORT.md`](../../investigate/project-awareness/INVESTIGATION_REPORT.md),
probe [`probe_project_awareness.py`](../../investigate/project-awareness/probe_project_awareness.py).
Every number in this document was printed by that probe.

---

## 1. The decision this document asks for

Whether the agent should learn a project **once, cheaply, and before it is
asked** — instead of learning it **again, expensively, on every question**.

The measurement says the second path is the one that runs today: the
system prompt carries **19 tokens** about the project (its name, its type,
a path), and everything else costs a tool call.  A listing of the tree is
**7,677 tokens — 94% of the window** — and one code file is **1,985 tokens**
at the median.  The project is **2,196,419 tokens, 268 windows**: it does
not fit a prompt, and no arrangement of reading makes it fit.

The proposal is three layers, and they are ordered by what they cost.  The
operator asked for the third; the first two are what make it worth having.

---

## 2. What is true today

| | |
|---|---|
| the project as one prompt | 2,196,419 tokens = 268 × 8,192 |
| what the prompt says about it | 19 tokens: `- **agent-torvalds** (Python): . [confidence: 1.00]` |
| the description the workspace records | loaded by the engine, rendered nowhere |
| the active-project block | never rendered — the orchestrator asks for a prompt without a question |
| that block, when asked for | raises `ValueError: Invalid placeholder in string` (`${confidence:.2f}` is not a `string.Template` placeholder) |
| a listing of every path | 7,677 tokens (94% of a window) |
| one code file | 1,985 tokens median, 2,995 mean |
| the five largest files | 86,267 tokens (10.5 windows) |
| the project's own pages | 681,725 tokens (83 windows) |
| 5 retrieved chunks @ 2,000 chars | 2,500 tokens (30.5%) |
| 5 retrieved chunks @ 1,000 chars | 1,250 tokens (15.3%) |
| a symbol map of the project | 10,112 definitions, 164,105 tokens (20 windows) |

Two of those rows are a defect and not a design (`rendered nowhere`,
`raises`).  They are reported in the investigation and fixed in a change of
their own; this proposal assumes they are fixed and does not depend on it.

---

## 3. Goals and non-goals

**Goals.**

1. The agent knows what the project *is* — its layout, its entrypoints, its
   test command, its conventions — without a tool call.
2. The agent can answer "where is this thing" without reading the tree.
3. The agent can answer "how does this project do X" when X is a concept
   and not a name.
4. Every one of the three has a **measured** cost, paid once, and visible
   to the operator.
5. The project keeps working when the index is absent, stale, or was never
   built: the layers degrade, the agent boots.

**Non-goals.**

* A general code-understanding model, a linter, or a replacement for the
  tests.  This is retrieval, not comprehension.
* Indexing the operator's other projects.  The workspace can hold several;
  the index is per project, built on demand.
* A chat memory.  The memory already exists (`chat_manager/`); this adds
  knowledge about the code, not about the conversation.
* Watching the filesystem.  The rebuild is explicit or at session start;
  a file watcher is a decision for later, with its own measurement.

---

## 4. The three layers

### Layer 0 — the profile

A **page about the project**, generated once, stored in the project, and
carried in the system prompt.

It is not a summary written by a model.  It is a page assembled from what
the project already declares, plus the few facts the scanner can see:

| section | where it comes from |
|---|---|
| name, type, language, framework, version | `.agentworkspace.json` (`metadata`) |
| the layout — the top-level directories and what lives in them | one `git ls-files` pass, grouped |
| the entrypoints | the `actions` of the workspace (`run`, `build`, `test`, `clean`) |
| the test command and the note about known failures | the same, plus `docs/ci.md` if present |
| the conventions | `DEVELOPMENT_RULES.md` (headings only), the skill names of `.torvalds/skills/` |
| the files a newcomer reads first | the root pages, and the three largest modules of each top-level package |

**Budget: 400–600 tokens.**  It is the only layer that costs anything on
every request, so it is the only one that has a budget in the prompt, and
it is generated as text with a hard limit — a project that has more to say
than fits gets a page that points at the rest, not a longer page.

**Format.**  Markdown, `## Project` section, appended to the system prompt
after the registered projects.  Written to `.torvalds/project/PROFILE.md`
so that it is reviewable, diffable and editable by the operator — a
generated file the operator can correct is worth more than a prompt
fragment nobody can see.

**Regeneration.**  On `load_project`, on an explicit tool call, and when
the workspace file changes.  Not on every request: the profile is a file,
not a computation.

### Layer 1 — the map

A file of **definitions**, one line each, generated by parsing the source:

```
project_manager/scanner.py:22 ProjectScanner
project_manager/scanner.py:39 ProjectScanner.scan_directory
components/context_guard.py:304 select_context_window
```

* Python: `ast` — functions, asynchronous functions, classes, methods,
  module-level constants.
* Other languages: not in this proposal.  The project is Python; a parser
  per language is a cost with no measured benefit today.
* **Cost: 164,105 tokens on disk, 0 in the prompt.**  Without `tests/` and
  `investigate/`: 82,921 tokens, 5,203 definitions.
* **Query: a substring or regular match**, exactly as `grep` would do it —
  no embedding, no model, no store.  A tool returns at most 20 matches with
  their `path:line`, and the agent reads the file it picked.

Why this is a layer of its own: it answers the question that semantic
retrieval answers *worst* — a name is not a meaning — and it answers it
exactly, for the cost of a grep on a file the project generates.

### Layer 2 — the index

The RAG: chunks of the source and the docs, embedded, retrieved by meaning.

| decision | value | why |
|---|---|---|
| chunk size | 1,000 characters, 100 overlap | 1,250 tokens per 5 results — 15% of a window; the 2,000-character default costs 30.5%, more than the median file it replaces |
| top-k | 5 for a question, 3 default in the tool | 5 results at 1,000 characters fit; the model can ask again |
| embedding model | `nomic-embed-text` | already configured in `agent_tool_retriever.py`, already installed on the operator's machine, 274 MB |
| what is indexed | code, `docs/`, the root pages, the skill bodies | 1,211,494 tokens and 2,840 chunks *without* `tests/` and `investigate/`; the two are 45% of the corpus and answer few questions about the code |
| what is never indexed | `.env`, keys, credentials, binaries, `.git`, `.venv`, `__pycache__` | a secret in an index is a secret in a prompt |
| store | `SimpleVectorStore` persisted to `.torvalds/project/index/`, `PGVectorStore` when the database is configured | the Postgres vector store is a dependency the project already declares but does not use; making it *required* would turn an optional feature into a boot failure |

**Build cost: 2,840–5,159 embedding calls**, depending on the corpus and
the chunk size, on the first run only.  Incremental afterwards: a chunk is
re-embedded when its file changed, and "changed" is a `git` blob hash in a
manifest — not an mtime, which lies after a checkout.

---

## 5. The tools

A new toolkit, `toolkits/project-awareness-toolkit/`, in the shape every
toolkit of this project has: the library half (`profile.py`, `symbols.py`,
`index.py`, `manifest.py`) imports no framework, and
`agent_project_awareness_toolkit.py` is the only module that knows about
the agent.  Registered in the alias registry, its tests in `pytest.ini`,
its metadata in `pyproject.toml` — the four obligations of the
`add-toolkit` procedure.

Four tools, and their return budgets are part of the contract:

| tool | arguments | returns | budget |
|---|---|---|---|
| `project_profile` | `path="."`, `regenerate=False` | the profile page | ≤ 600 tokens |
| `find_definition` | `name`, `kind=None`, `path="."` | `path:line name` for the matches | ≤ 300 tokens |
| `search_project` | `query`, `k=3`, `scope="code"` | the chunks, each headed by `path:lines` | ≤ 1,250 tokens at k=3 |
| `project_index_status` | `path="."` | whether the index exists, when it was built, how many chunks, what is stale | ≤ 150 tokens |

The tools go to the **retriever**, not to the prompt — the same decision
the MCP toolkit made, for the same reason: a tool schema in the prompt is
paid on every request for a feature most requests never touch.

`search_project` returns **locations and text**, never a synthesized
answer: the model reads the chunk and then reads the file if it needs to.
A retriever that answers in prose is a retriever whose mistakes cannot be
checked.

---

## 6. Settings

Following the `Setting` pattern of `components/config.py`, with the
environment variable in the second column and a default that keeps the
feature off until the operator asks for it:

| key | environment | default | meaning |
|---|---|---|---|
| `project_awareness.profile` | `TORVALDS_PROJECT_PROFILE` | `true` | render the profile into the system prompt |
| `project_awareness.profile_token_limit` | `TORVALDS_PROJECT_PROFILE_TOKENS` | `600` | the hard limit of the page |
| `project_awareness.symbols` | `TORVALDS_PROJECT_SYMBOLS` | `true` | build the map, and the `find_definition` tool |
| `project_awareness.index` | `TORVALDS_PROJECT_INDEX` | `false` | build and use the vector index |
| `project_awareness.index_chunk_chars` | `TORVALDS_PROJECT_INDEX_CHUNK` | `1000` | chunk size |
| `project_awareness.index_top_k` | `TORVALDS_PROJECT_INDEX_TOP_K` | `3` | results per question |
| `project_awareness.index_exclude` | `TORVALDS_PROJECT_INDEX_EXCLUDE` | `tests/,investigate/` | the prefixes left out of the corpus |

The index is **off by default**: it is the only layer that needs a build,
and a first run that spends five thousand embedding calls without being
asked is a first run that looks broken.

---

## 7. How the layers degrade

Every layer fails into the agent still running, because each one is
knowledge and not a capability:

| the failure | what the agent does |
|---|---|
| Ollama is not running | the profile and the map still work; `search_project` says the index cannot be reached; the tools of the project are still retrieved by the tool retriever (which also uses embeddings — it already has this failure today) |
| the index was never built | `search_project` says so, with the command that builds it; `project_index_status` is where the model looks |
| the index is stale | the answer carries the age of the index and the number of changed files |
| the profile is missing | it is generated from the workspace file at the moment it is asked for |
| the project is not a git repository | the map and the profile work from a directory walk; the manifest falls back to size and mtime |
| the project is enormous | the build is capped (`project_awareness.index_max_chunks`), and the cap is reported rather than silently applied |

---

## 8. Privacy — Rule 7, and the new surface it creates

This feature copies the project into a store.  That is a new place for a
private path to reach, so the rules are stated before the code:

1. **Nothing is indexed from outside the project directory.**  The build
   walks the project root; a symlink that leaves it is not followed.
2. **No secret is indexed.**  `.env`, `.git`, keys, certificates and the
   files named by a deny-list are skipped, and the skip is logged — the
   operator must be able to see what was left out.
3. **The paths in the index are relative to the project root**, the way
   the probe prints them and the way a documentation prints them.  A chunk
   that carries an absolute path of the machine never enters the store.
4. **The profile carries no host name and no account name.**  It is
   generated from the workspace file and the tree, and both are already
   inside the rule.
5. **The check is a test, not a promise.**  `tests/test_no_user_paths.py`
   reads the generated artifacts too — the profile, the map, and the
   manifest — because a generated file is a file that gets committed, and
   this project commits its `.agentworkspace.json`.

---

## 9. The ledger

What the operator pays, per request and once:

| | once | every request | when a question asks |
|---|---|---|---|
| today | — | 326 tokens of prompt (19 about the project) | 1,985–20,902 per file, plus 7,677 for a listing |
| layer 0 | generation | ~400–600 tokens | — |
| layer 1 | a parse of the tree | 0 | ~300 tokens |
| layer 2 | 2,840–5,159 embedding calls | 0 | ~750–1,250 tokens |

The prompt grows by the profile and nothing else.  That is the whole point
of the ordering: the layers that cost per request (there is one) are the
layers with a budget, and the layers that cost once are the layers the
retriever can reach.

---

## 10. Phases

Each phase is a change of its own — a branch, a pull request, a report of
what it measured.

### Phase 0 — the defect, and the profile

The `ValueError` of `project_manager/prompt_engine.py` is fixed, the
per-turn path is called with the question, and the profile is generated
and rendered.

**Acceptance:** a fresh session on this project starts with a prompt whose
project section names the layout, the entrypoints, the test command and
the conventions, in ≤ 600 tokens; `generate_prompt("hello")` does not
raise; the parity test of the two orchestrators still passes.

### Phase 1 — the map

The parser, the generated file, `find_definition`,
`project_index_status` for the map.

**Acceptance:** the ten questions of the investigation
(`INVESTIGATION_REPORT.md` §5) are answered by one `find_definition` call
for the six of them that name a thing, and by one retrieval plus one read
for the four that do not.

### Phase 2 — the index

The chunker, the embeddings, the store, the incremental manifest,
`search_project`; the profile and the map are not touched.

**Acceptance:** the four conceptual questions of the same set are answered
with one retrieval and at most one read; a rebuild after touching one file
re-embeds one file; a run without Postgres works; the suite passes with
the index off, on, and stale.

### Phase 3 — the decisions this proposal leaves open

Auto-build at session start, a file watcher, the corpus for other
languages, the use of the index for the tool retriever's own queries.
None of them is decided here, because none of them has a measurement yet.

---

## 11. The alternatives, and why they lost

| alternative | cost | why not |
|---|---|---|
| **put the tree in the prompt** | 2,196,419 tokens | 268 windows.  Not a trade-off, a category error |
| **put the pages in the prompt** | 681,725 tokens | 83 windows — and 60% of that is `investigate/`, which answers questions about the past |
| **the default RAG (2,000 characters, k=5)** | 2,500 tokens per question | costs 26% *more* than reading the median file it replaces; the win is which file, not how many tokens |
| **a summary written by the model** | 1 model call per file | 717 files × a call, and a summary that drifts from the code with nothing to check it against.  The profile is generated from declarations, so it can be diffed |
| **`llama-index` `CodeSplitter` only** | the same index | not wrong, just later: the chunking strategy of phase 2 is a measurement, and a tree-sitter grammar is a dependency this project does not have |
| **the map only, no index** | 0 per question | answers "where is X" and nothing else; the operator asked for "how does X work", which a name cannot answer |
| **the index only** | 5,159 embeddings | it is the most expensive layer, it fails without Ollama, and it answers "where is X" worse than a grep |

The last two rows are the reason the layers are not a menu: layer 1 is
cheap and exact, layer 2 is expensive and semantic, and any real question
about a codebase needs both.

---

## 12. Open questions for the operator

1. **Which corpus.**  The evidence says `tests/` and `investigate/` are
   45% of the project and rarely the answer to a question about the code.
   Leave them out by default, or index everything and filter at query
   time?
2. **Where the store lives.**  `.torvalds/project/index/` inside the
   project (visible, committable by accident) or a directory of the
   application keyed by project path (invisible, lost on a move)?
3. **The build trigger.**  Explicit command only, or at the start of a
   session when the tree changed?  The first is honest; the second is what
   an operator actually wants.
4. **The profile's author.**  Generated from declarations only (this
   proposal), or allowed to use the model once and be reviewed by the
   operator like any other file?

---

## 13. What this proposal does not claim

* It does not claim the agent will write better code.  It claims the agent
  will stop paying a listing to learn a name.
* It does not claim the retrieval is accurate.  Accuracy is measured in
  phase 2, against the ten questions, and the number will be published
  with the phase.
* It does not claim layer 2 is cheap.  It is 2,840–5,159 embedding calls,
  and the operator pays them once per project.
