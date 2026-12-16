# Implementation Report — phase E of the RAG module

**Status:** implemented and measured on this project. The agent is given the
retrieval of its own project through a toolkit of its own, and every failure of
the engine reaches it as a sentence instead of an exception. This closes the
last phase of [`docs/proposals/rag-module.md`](../../docs/proposals/rag-module.md).
**Branch:** `feature/rag-phase-a`, which carries the code of phases A to E.

---

## 1. What is in the change

Phase E is **adapter work in another package, importing the engine** (section 12
of the proposal). The engine, `RAG/`, gained exactly one thing: the defect of
section 5 of this report, which the toolkit's own tests found.

| file | what it is |
|---|---|
| `toolkits/project-rag-toolkit/settings.py` | `ProjectRagSettings` — the two switches that belong to the agent, and the engine's settings, which are not spelled twice |
| `toolkits/project-rag-toolkit/tools.py` | `ProjectRag`, `search_project`, `project_index_status`, `warm_index` — the two tools as **text in, text out**, with no framework import |
| `toolkits/project-rag-toolkit/agent_project_rag_toolkit.py` | the LlamaIndex adapter — the one module that knows about the framework |
| `toolkits/project-rag-toolkit/tests/` | 78 tests: the boundary, the settings, the layout, and the two states of the adapter |
| `toolkits/project-rag-toolkit/README.md`, `pyproject.toml`, `py.typed` | the four obligations of the `add-toolkit` procedure |
| `toolkits/__init__.py` | the alias `toolkits.project_rag_toolkit`, and the adapter declared as never published eagerly |
| `pytest.ini`, `tests/test_no_stray_test_files.py` | the test directory in `testpaths`, and in the rule that follows `pytest.ini` |
| `tests/test_toolkit_alias_contract.py` | the toolkit and its adapter in the two tables the contract is parametrized over |
| `agent-torvalds.py`, `agent_tool_retriever.py`, `agent_tool_selection.py` | the guarded import, `_collect_all_tools`, `include_project_rag_tools`, and the selection menu |
| `RAG/corpus.py`, `RAG/tests/test_corpus.py` | the defect of section 5, and the two tests that hold it |
| `README.md`, `CHANGELOG.md` | the toolkit in the index of documents and in its own section 21 |

## 2. The numbers, on this project

Index: 382 files, **6,272 chunks**, `ollama:nomic-embed-text`, 26 MB on disk.

```bash
TORVALDS_PROJECT_INDEX=true python -c "..."     # the toolkit, not the CLI
```

| what | measured |
|---|---|
| `warm()` over an index 8 files behind | **78 chunks embedded, 6,194 reused, 1.26 s** (1.33 s through the toolkit) |
| `warm()` again, nothing changed | **0.06 s**, no note — a build that embeds nothing and writes nothing |
| `project_index_status()` | **0.07 s** |
| `search_project(question, 3)` | **0.13 s**, 3,110 characters — **~739 tokens** |
| the whole adapter, `get_all_tools()` with the index off | an empty list, no read of the store, no build |

Three questions, and what came back at `k=3`:

| question | rank 1 | the other two |
|---|---|---|
| how is the context window trimmed | `CHANGELOG.md:5717-5734` (0.67) | `components/context_guard.py:33-59` (0.66), `components/hitl_agent.py:464-485` (0.64) |
| where is the retry of the llm call | `CHANGELOG.md:1504-1523` (0.70) | `CHANGELOG.md:1521-1541` (0.69), `components/llm_retry.py:111-138` (0.66) |
| how does the tui draw the document pane | `docs/tui/hotkeys.md:33-52` (0.70) | `components/tui/markdown_view.py:157-178` (0.68), `docs/tui/hotkeys.md:1138-1154` (0.67) |

**The right file is in the top three in all three, and it is not first in two of
them — because of the changelog.** `CHANGELOG.md` is one file and **431 chunks,
6.9% of the whole corpus**, more than the next five files together; it is prose
about the project written in the words a question about the project uses, so it
wins the rank that a question about the code should lose. This is the phase E
measurement that matters, and it is a **corpus policy** question, not an engine
one: the answer is the open question 1 of the proposal, made concrete. It is not
decided here.

## 3. The boundary, which is what the phase is for

The engine raises and never decides that a failure is unimportant (section 9.3).
The adapter decides, and the decision is one sentence per failure:

| the failure | what the model reads |
|---|---|
| `IndexMissing` | *there is no index at `.torvalds/project/index`. What to do: `python -m RAG build`* |
| `IndexStale` | the answer, and *the index is behind the project: 3 file(s) have changed since it was built…* |
| `IndexIncompatible` | *the index cannot be used with these settings: …* |
| `EmbedderUnavailable` | *the embedding model nomic-embed-text is not reachable at `<url>`* |
| `EmbedderMismatch` | *the index was built with `ollama:nomic-embed-text`, this call uses `hash-256`* |
| `IndexCorrupt`, `CorpusError` | the message, and the hint the engine wrote |

The tests hold **all seven** to it, by making the tool call an index that raises
each of them.

Two things are deliberate and are worth stating:

* **A stale index answers.** Refusing is right for a caller that insists on
  freshness, and that caller is the command line. For a conversation, the useful
  default is the answer plus the number of files that moved since.
* **An untyped failure is not swallowed.** A `RuntimeError` from the engine is a
  defect, and a boundary that caught it would charge a bug of ours to the
  operator's server. The `except` clauses name `ProjectRagError` and
  `ValueError`, and one test asserts that anything else escapes.

## 4. The acceptance of phase E, item by item

The proposal asks for the tool, the settings of the agent, the profile's
paragraph, the prompt, and the decision to build at session start.

| item | where it is |
|---|---|
| the `search_project` tool | `tools.py`, `agent_project_rag_toolkit.py`, registered in the three collection points |
| the settings of the agent | `settings.py`; the engine's settings are read by the engine, and the agent passes the switch |
| the prompt | **not needed, and that is the decision**: the two tools go to the retriever and not into the prompt, the way the MCP toolkit's tools do — a schema in the prompt is paid on every request |
| the profile's paragraph | **not in this change**: the profile is layer 1 of the *other* proposal, and it has no code. The toolkit's README says so |
| the build at session start | `warm()` — an existing index is brought up to date, the first one never |

## 5. The defect the toolkit found in the engine

The tests gave the engine an index directory of their own (`.index`) inside the
fixture project, and the build indexed it:

```
the index holds 6 chunk(s) of 6 file(s) … .index/chunks.jsonl, .index/manifest.json, .index/meta.json changed
```

The store's own files had become part of the corpus. They change with the build
that reads them, so **a build over a fresh index was never fresh again**: the
next build found the store changed, re-embedded its own text, changed it again.
Only the default directory hid it — `.torvalds/` is on the deny-list — so the
defect was one setting away from every operator who moved the index.

`scan_corpus` now excludes `Settings.index_dir` **by the settings** and not by a
name in the deny-list, in both ways a path is reached: the walk prunes the
directory and counts it once as `ignored_dir`, and `_read` refuses a path
underneath it, which is the case a repository reaches through `git ls-files`.
Two tests in `RAG/tests/test_corpus.py` hold it, one for each path.

## 6. What is deliberately not here

* **The profile and the symbol map.** Layers 1 and 3 of
  `docs/proposals/project-aware-agent.md`, never built. The older proposal put
  all four tools in one `project-awareness-toolkit`; a toolkit carrying one of
  the four would be a name that lies, so this one is named after the index it
  adapts. A profile toolkit either joins this one — and the name changes with
  it — or gets a name of its own.
* **A score floor in `search_project`.** The engine returns the k nearest and
  never fewer, so a word that is in no file of the project comes back with
  `0.00` beside three chunks. A floor would have to be a cosine threshold, and
  cosine behaves differently for the two embedders — the fixture's 0.0 is
  "nothing in common", a model's 0.0 never happens. A floor that is right for
  one embedder is a floor that lies about the other, so the scores are printed
  and the decision is left where it can be made: with the thing reading them.
* **A background build.** `get_all_tools()` warms the index synchronously, and
  it costs 1.26 s on a project that moved and 0.06 s on one that did not. A
  thread would buy those seconds and cost a store written while the agent reads
  it.
* **The measurement of whether the model uses the tools well.** The proposal
  says it needs its own measurement (section 14), and it does: the numbers above
  are the tool's, not the agent's. That is a run against a live model with the
  index on, and it is not in this change.

## 7. Limits, stated rather than discovered later

* **The adapter reads the environment once, on the first call.** A tool is handed
  to LlamaIndex as a plain function, and every parameter of its signature becomes
  a field the model can set — so the settings cannot be a keyword argument
  without handing the model a way to point the search at another project.
  `reset_settings()` is the seam the tests use, and nothing in the agent calls
  it.
* **`warm()` costs a status of the whole corpus** — 0.06 s on this project, and
  the price of the honest answer: it hashes every file to learn that nothing
  changed.
* **The first tool call of a session pays for the store.** `search()` re-reads
  the 19 MB matrix on every call — phase B measured 102.9 ms of which 3.0 ms is
  the arithmetic. A search through this toolkit measured 0.13 s here. Holding a
  loaded store is the change that gets the rest back, and it is not in this one.
* **The index is warmed, not proven.** A model swapped behind the same name
  (`nomic-embed-text` re-pulled at another version) cannot be detected, so a
  warm index can carry vectors from a model that no longer exists. Phase D said
  the same, and a model digest is still the fix.
* **The changelog dominates the corpus** (section 2). The tool's answers are
  honest and the rank is wrong for a question about the code. Nothing in this
  change makes retrieval better.

## 8. The commands of the phase

```bash
python -m RAG build                                  # once, and after the project moves a lot
pytest toolkits/project-rag-toolkit/tests -q         # 78 tests, offline, no model
pytest RAG/tests -q -m "not integration"             # 160 tests, the engine
TORVALDS_PROJECT_INDEX=true python -c \
  "from toolkits.project_rag_toolkit import ProjectRag; \
   print(ProjectRag.from_env().search('how is the context window trimmed'))"
```

The five phases are done, and the proposal ends here: the module can be tested
alone, and the agent is a caller of it.
