# Implementation Report — phase C of the RAG module

**Status:** implemented, measured, offline by default and online on demand. The
real embedder — `nomic-embed-text` over Ollama — with batching, retries, a typed
failure, the `integration` marker and the ten questions of the investigation
measured with a model and published below, whatever the score.
**Specification:** [`docs/proposals/rag-module.md`](../../docs/proposals/rag-module.md),
phases of section 12. This report is the evidence for the acceptance of **phase
C** — the real embedder, and the first honest numbers — and for nothing after it.
**Branch:** `feature/rag-phase-a`, which carries the code of phases A to C.

---

## 1. What is in the package

| file | what changed |
|---|---|
| `embedder.py` | `OllamaEmbedder`, and `embedder_for`/`embedder_named` construct it instead of refusing it by name |
| `index.py` | `open_index` hands the settings to the embedder it reconstructs, because the address of the server is a setting |
| `__init__.py` | `OllamaEmbedder` is public API |
| `cli.py` | the build report prints the embedder; the help of `--embedder` no longer calls the model a future phase |
| `errors.py`, `settings.py`, `corpus.py`, `chunker.py`, `manifest.py`, `store.py` | unchanged — `EmbedderUnavailable`, `embed_model` and `ollama_base_url` were already there and are now used |

Nothing was added to `requirements.txt`: `httpx>=0.27` was already a dependency
of the project. Nothing was added to `pytest.ini` either — the `integration`
marker was declared there before phase C had a test to put behind it.

## 2. The first honest numbers

Measured on this repository, with the model and the default settings, on one
machine:

```bash
$ python -m RAG build
project      agent-torvalds: 381 files, 5,127,990 bytes
corpus       5,105,471 characters, ~1,276,368 tokens (4 characters each)
chunks       6,238 at 1,000 characters with 100 of overlap
embedder     ollama:nomic-embed-text
embedding    6,194 calls, 44 chunks reused
skipped      excluded 363  ignored_dir 0  denied 0  outside_root 0  symlink_dir 0
             not_a_file 1  too_large 0  binary 0  unreadable 0
build        381 files, 6,238 chunks, 6,194 embedded, 44 reused, 53.19s
wrote        .torvalds/project/index
```

* **6,194 embedding calls travel in 97 HTTP requests** — batches of 64, the
  proposal's number. Batching is the whole difference between 97 connections and
  6,194, and it is why `endpoint` is `/api/embed` and not the older
  `/api/embeddings`, which takes one text per call.
* **The index is 26 MB**, of which `vectors.npy` is **19 MB**: 6,238 × 768 × 4
  bytes. The proposal predicted 18.8 MB for the matrix in section 7.6 and the
  prediction was right to within the chunks added since.
* **A second build of the same tree costs the same 55.14 s**, with the same
  6,194 calls. That is phase B's stated limit and not a defect of this phase:
  every build embeds the whole corpus, and carrying vectors across is phase D.

### What a search costs, separated, at 768 dimensions

| step | phase C (768 dims) | phase B (256 dims, for scale) |
|---|---|---|
| embed the question | **34.3 ms** | (in the 102.9 ms total) |
| load the store from disk | **122.1 ms** | 87.2 ms |
| freshness check of the corpus (381 files) | **23.1 ms** | 20.0 ms |
| cosine scan of 6,238 vectors | **5.2 ms** | 0.4 ms |
| the whole search | **184.6 ms** | 108 ms |

The scan grew by a factor of thirteen and is still 3% of the call. A real model
makes the matrix bigger, not the arithmetic more expensive, and the conclusion of
phase B survives unchanged: the caller that searches in a loop holds a loaded
store as an argument — phase D or E — and not as a module global, which R3
forbids.

## 3. The ten questions, measured and published

The ten questions were chosen in `INVESTIGATION_REPORT.md` before any of this was
built, each with the file that answers it. The criterion there is "the file is
found with one retrieval or one map lookup, and one read". Measured with
`nomic-embed-text` at 1,000-character chunks, `k=5`:

| question | the file that answers it | rank | what came first |
|---|---|---|---|
| where are the tools of a query retrieved? | `agent_tool_retriever.py` | **1** | — |
| how is the context window trimmed? | `components/context_guard.py` | **2** | `CHANGELOG.md` |
| what does the agent do when the model returns 500 twice? | `components/llm_retry.py` | — (9) | `components/hitl_agent.py` |
| where does a skill body come from? | `components/skills.py` | — (7) | `components/skills_tools.py` |
| how is the type of a project detected? | `project_manager/scanner.py` | **3** | `project_manager/manager.py` |
| which settings are read from the environment? | `components/config.py` | **1** | — |
| where is the MCP server configured? | `toolkits/mcp-toolkit/config.py` | **3** | `toolkits/mcp-toolkit/server.py` |
| what writes the log file and rotates it? | `components/file_logging.py` | **1** | — |
| how does the multi-window console talk to the agent? | `components/tui/state_bridge.py` | — (beyond 20) | `agent-torvalds-mw.py` |
| where is the CI gate? | `scripts/ci_test_gate.py` | **1** | — |

**4 of 10 in the top one, 7 of 10 in the top five, 7 of 10 in the top twenty.**

Three things this table says, in the order they matter:

1. **7 of 10 is a real result, and the misses have a shape.** In four rows the
   file ranked first is a *sibling* in the same directory — `manager.py` over
   `scanner.py`, `server.py` over `config.py`, and, among the three misses,
   `skills_tools.py` over `skills.py` and `hitl_agent.py` over `llm_retry.py`.
   Being second-best in the right directory is what ranks a file seventh and
   ninth out of 6,238 chunks, and it is the behaviour of a model this size on a
   question about a subsystem rather than a file: the corpus of one project is
   the hard case for a small local model, because everything resembles
   everything.
2. **The one failure that is not near-miss** is `state_bridge.py`, absent from the
   top twenty of a question that names neither the file nor the module. The
   top hit, `agent-torvalds-mw.py`, is a plausible answer to "the multi-window
   console", which is the failure mode of a retrieval that reads the question and
   not the corpus.
3. **`CHANGELOG.md` ranking second for the context window** is the same effect
   from the other side: this repository's changelog documents its own features in
   prose, so it answers conceptual questions in words that source comments do not.
   A corpus that includes prose *about* the code will keep doing this, and a
   caller that wants code answers can exclude it — the setting exists.

**A floor, not a claim.** `test_integration.py` asserts 7 of 10, which is what
phase C measured. It does not assert 10, and it does not assert that the top one
is right. The number is a regression guard: a change that makes retrieval worse
than the day it was published fails there instead of being discovered by an
operator.

## 4. The acceptance of phase C, item by item

| what section 12 asks | result |
|---|---|
| a first build of this project, with the wall time and the number of calls printed | **53.19 s, 6,194 calls in 97 requests, 26 MB of index** — section 2 |
| the ten questions measured and published, whatever the score | **4/10 at rank 1, 7/10 at rank 5** — section 3, and the three misses are named |
| `pytest -m "not integration"` still green with Ollama stopped | **153 passed, 3 deselected, in 1.6 s**, with `TORVALDS_OLLAMA_HOST` pointing at a closed port; the integration half **skips in 0.85 s** with the reason `Connection refused` |

On the third row, said plainly: the operator's Ollama daemon was **not** stopped
to run that check, because stopping a service the rest of the machine may be
using is not mine to do. The check that was run is the equivalent one — the
address of the server was pointed at `http://127.0.0.1:1`, where nothing listens,
which is what a stopped server looks like to every code path in this package. The
offline half never reads that address at all, and `test_no_network.py` holds that.

## 5. What the repository needed besides the package

* **`requirements.txt`** — nothing. `httpx>=0.27` was already there, and the
  client is imported inside the method that opens a socket.
* **`pytest.ini`** — nothing. The `integration` marker was already declared as
  "tests that require a real device or network access".
* **`test_embedder.py`** — the model is tested offline with
  `httpx.MockTransport`, so the batching, the retry, the rejection and the three
  ways a response can be wrong are exercised on a machine with no Ollama: batches
  of 64/64/22 for 150 texts, a request that fails twice and succeeds on the third,
  a 404 that is not retried, a vector of another length, a body without
  embeddings, and a connection that is refused.
* **`test_no_network.py`** — two tests added, and one of them holds something
  worth naming: the retry loop catches the client's error tree and **not**
  `Exception`. With `socket.socket` replaced by a raiser, the `AssertionError`
  of the fixture escapes the loop. An embedder that caught everything would
  report a defect of its own as "the server is down", which is an operator's
  problem charged to the wrong hour.
* **`test_cli.py`** — the test that asserted the module refuses the model by name
  would now be a test that asserts a falsehood, so it became its counterpart: a
  build with `--embedder ollama` against a closed port exits 2, prints one line
  naming the model and the address, writes no index and leaves no `index.tmp`.

## 6. Limits, stated rather than discovered later

* **A build embeds the whole corpus, every time.** 55 seconds and 6,194 calls on
  this project, again and again. Phase D is what fixes it, and the manifest that
  makes it possible is written and compared already.
* **A search costs 184.6 ms and 0.4% of it is the arithmetic.** The matrix of a
  768-dimension model is 19 MB, and every `search()` re-reads it. The answer is a
  loaded store passed as an argument (phase D or E), not a cache.
* **7 of 10 is the score of this corpus with this model at this chunk size.** It
  is not a property of the module, it does not transfer to another project, and a
  larger model or a different chunk size would move it in either direction. The
  number is published so that a later change has something to be worse than.
* **The three misses are not diagnosed here.** `llm_retry.py` at rank 9,
  `skills.py` at rank 7 and `state_bridge.py` outside the top 20 are facts. The
  plausible causes — a corpus that carries prose about the code, chunks that cut
  a definition in half, a question that describes a behaviour and not a file — are
  hypotheses, and answering them is not phase C's work.
* **The integration index is a cache, not an artifact.** It lives in
  `.torvalds/project/rag-integration`, which is inside the project (the settings
  require that) and gitignored, and it is deliberately not the operator's own
  index directory: a test that overwrites what an operator built is a test that
  has to be explained.

## 7. One defect this phase found and did not fix

`status` prints this, on a tree whose index is fresh:

```
next build   would embed 0 chunks and reuse 6,238
```

and a build of that same tree prints:

```
embedding    6,194 calls, 44 chunks reused
```

The plan is right — the manifest knows that no file changed and that no chunk
needs embedding — and the build does not follow it, because reading the old store
back is phase D. So the line is a promise the build does not keep, and it is a
promise printed by the command an operator runs *before* paying 55 seconds.

It is not fixed here: making `status` truthful means either changing what it
promises or making the build keep the promise, and the second is phase D's
acceptance, item by item. What phase C can do is say it in a report rather than
leave it to be discovered.

## 8. The first command of phase D

```bash
python -m RAG build                       # 6,194 calls today; 0 when phase D reads the store
python -m RAG status                      # and its "next build" line becomes true
printf '\n' >> components/config.py && python -m RAG build   # one file, its chunks, and no others
```

Phase D is the incremental rebuild: read the old store, carry the vectors of the
chunks whose hash did not change, and make `status`'s promise the build's
behaviour. The store, the embedder, the index and the four commands do not
change: that is what a manifest of content hashes and a protocol of three names
were for.
