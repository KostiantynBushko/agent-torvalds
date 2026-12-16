# Implementation Report — phase B of the RAG module

**Status:** implemented, tested, offline. The store, the fixture embedder, the
three verbs and the four commands, on top of the phase A package, with no
dependency added to `requirements.txt` — `numpy` was already there.
**Specification:** [`docs/proposals/rag-module.md`](../../docs/proposals/rag-module.md),
phases of section 12. This report is the evidence for the acceptance of
**phase B** — the fixture embedder, the store and the three verbs — and for
nothing after it.
**Branch:** `feature/rag-phase-a`, the branch that starts where the
investigation of this proposal ends and carries the code of both phases.

---

## 1. What is in the package

| file | what it is |
|---|---|
| `embedder.py` | the `Embedder` protocol of three names, and `HashEmbedder` — the fixture, with no model in it |
| `store.py` | the `Store` protocol, `NumpyStore` — brute-force cosine over a float32 matrix — and the names and version of the files of the index |
| `index.py` | `ProjectIndex` with `build()`, `search()`, `status()`, `open_index()` and `selftest()`, and the two reports |
| `cli.py` | `build`, `search`, `status`, `selftest`, and the exit codes a script branches on |
| `__init__.py` | the public API of the two phases: the types of section 6, `open_index`, `selftest` |

Unchanged, and used rather than modified: `settings.py`, `corpus.py`,
`chunker.py`, `manifest.py`, `errors.py`. The manifest of phase A already
carried the whole of the incremental comparison, and phase B is the first caller
of it.

## 2. What it says about this project

Measured on this repository, with the fixture embedder
(`TORVALDS_RAG_EMBEDDER=hash`), at the default 1,000/100:

```bash
$ python -m RAG build
project      agent-torvalds: 373 files, 5,033,408 bytes
corpus       5,011,012 characters, ~1,252,753 tokens (4 characters each)
chunks       6,121 at 1,000 characters with 100 of overlap
embedding    6,077 calls, 44 chunks reused
skipped      excluded 362  ignored_dir 0  denied 0  outside_root 0  symlink_dir 0
             not_a_file 1  too_large 0  binary 0  unreadable 0
build        373 files, 6,121 chunks, 6,077 embedded, 44 reused, 0.82s
wrote        .torvalds/project/index
```

The index on disk is **14.2 MB**, of which `vectors.npy` is **6.3 MB** — 6,121
rows × 256 dimensions × 4 bytes. With the 768 dimensions of the real model the
matrix alone is **18.8 MB**, which is the number section 7.6 of the proposal
predicted for the real embedder.

### What a search costs, separated

| step | measured |
|---|---|
| cosine scan of 6,121 vectors | **3.0 ms** |
| load the store from disk | **67.6 ms** |
| freshness check of the corpus (373 file hashes) | **32.3 ms** |
| the whole `search()` call | **102.9 ms** |

The arithmetic is not the cost, and the proposal says as much; what the proposal
did not say is that the *other* 100 ms exist. Every `search()` re-reads the
matrix and re-hashes the corpus. Neither is wrong — the freshness check is what
makes `IndexStale` honest, and reading the file is what makes a second process
see a rebuild at once — but a caller that searches in a loop (the agent of phase
E) pays it per question. The fix belongs to phase D or E: a loaded store held by
the caller as an argument. It cannot be a module-level cache, because R3 forbids
one, and that is the rule doing its job rather than getting in the way.

## 3. The six rules of the contract, and how each was checked

The four that phase B could break, with the test that holds each, and the
mutation that proves the test is not passing by accident — each mutation applied
by hand, run against the test that holds the rule, then reverted and checksummed:

| rule | held by | broken by | result |
|---|---|---|---|
| **R1** importing imports nothing of the agent | `test_standalone.py`, in a subprocess | `import llama_index` in `RAG/__init__.py` | caught |
| **R2** no path of the offline work reaches a socket | `test_no_network.py`, a full build and search with `socket.socket` replaced by a raiser | `socket.create_connection` in `NumpyStore.save` | caught |
| **R3** no hidden state, one reader of the environment | `test_settings.py`, two tests: the substring `os.environ` in any module but `settings.py`, and a module-level assignment in any module | a module-level cache and an `os.environ.get` in `embedder.py` | caught |
| **R5** the file system is a parameter | `test_index.py::test_a_build_writes_inside_the_index_directory_and_nowhere_else`, a snapshot of the whole tree before and after | a `write_text` beside the index | caught |

The harness restores every file and verifies the sha256 of the restore, and it
**refuses an anchor that is not unique in its file**. That refusal is not
decoration: the first version of the R2 mutation patched the `Store` protocol's
stub method instead of the implementation, the suite passed, and the harness
reported "MISSED" — a mutation that changes nothing proves nothing, and the
harness now says so instead of counting it as a rule that is not held.

**R4 (deterministic by default)** is held from the other side:
`test_embedder.py::test_the_same_text_gives_the_same_vector_in_another_process`
runs two interpreters and compares the bytes of the vector. **R6 (the suite runs
alone)** is held by the whole suite: it imports `RAG` and nothing of the agent,
and `pytest RAG/tests -q` is the only command needed to run it.

## 4. The acceptance of phase B, item by item

| what section 12 asks | result |
|---|---|
| `python -m RAG selftest` green | **3/3 questions found in the top 3**, exit code 0 |
| offline | the suite runs with `socket.socket` and `socket.create_connection` replaced by raisers (`test_no_network.py`, `test_selftest.py`) |
| in under two seconds | **0.11 s, 0.14 s, 0.13 s** wall clock, three runs, interpreter included |
| `pytest RAG/tests` green with the network blocked | **144 passed in 0.94 s** — 100 of phase A, 44 of phase B |
| R1, R2, R3, R5 each held by a test that fails when broken (verified by breaking them) | 4 of 4 caught, section 3 |

```bash
$ python -m RAG selftest
RAG selftest
  corpus      6 files, 6 chunks, ~94 tokens
  embedder    hash-256 (offline, deterministic)
  build       6 files, 6 chunks, 6 embedded, 0 reused, 0.00s
  search      3 queries, 3/3 found in the top 3
  cleanup     removed
  OK
```

The three questions are lexical on purpose — `retry backoff` → `retry.md`,
`overlap window` → `window.md`, `beta upper` → `beta.py` — because
`HashEmbedder` is lexical, and a question it cannot answer would prove nothing
but that.

## 5. What the repository needed besides the package

* **nothing for the mutations of section 3** — they were applied by hand and
  reverted. A harness that edits the source tree to prove the tests bite is worth
  one afternoon, not a file in the repository; the five tests stay, and they are
  what holds the rules.
* **`pytest.ini`** — nothing. `RAG/tests` was already in `testpaths` from phase
  A, and the twelve test files of the package are collected by it.
* **`requirements.txt`** — nothing. `numpy>=2.5.3` was already a dependency of
  the project and 2.5.4 is installed; the store imports it and adds not one line
  to the file.
* **`CHANGELOG.md`** — the entry of phase B, and the correction of one sentence
  of the phase A entry that phase B made false: the build no longer says it is
  phase B and exits 2.
* **The phase A report** — one bullet amended with a pointer: it says
  `--embedder` is not a flag, and phase B adds it, because section 7.8 of the
  proposal lists it and the flag is how an operator builds a fixture index
  without exporting a variable. The disagreement the phase A report worried
  about is caught by `EmbedderMismatch` on the next search.

## 6. Limits, stated rather than discovered later

* **Every build embeds the whole corpus.** The reuse the build reports is a
  text that appears twice *inside one build*, and not a vector carried over from
  the previous one. `Manifest.plan()` already computes what a real incremental
  rebuild needs, and phase D is what reads the old store and carries the vectors
  by chunk hash. Until then a rebuild of this project is 6,077 embedding calls
  with the fixture and 6,077 HTTP calls with the model.
* **A search costs ~103 ms**, and 97% of it is not the scan. Section 2.
* **`HashEmbedder` proves the machinery and not the retrieval.** The
  conceptual questions of the investigation — "how is the context window
  trimmed" — were answered correctly on this project in a spot check, and that
  is luck and not a property: the fixture matches words, and the four conceptual
  questions of the investigation are phase C's to measure with a model.
* **`search(strict=True)` re-reads the corpus.** That is what makes
  `IndexStale` truthful, and it is the expensive half of the call. The caller
  that knows a slightly older index is fine says `strict=False` — that is the
  decision of the adapter of phase E, not of this module (section 9.3).
* **The index of this repository is not in the change.** `.torvalds/` is
  ignored, and the index measured in section 2 was built, measured and deleted:
  the numbers do not need the artifact, and a 14 MB generated directory inside a
  pull request is a review nobody asked for.
* **No README section.** The module is documented by its proposal, its two
  reports and the docstrings of every file. The README gets its paragraph when
  the agent is wired in (phase E), because until then `python -m RAG` is a
  command the operator may run and not a thing the agent uses — and a README
  entry for a module that changes nothing in the product would be the first
  documentation of a dependency that does not exist yet.

## 7. The first command of phase C

```bash
python -m RAG selftest                       # still the smoke test, still one second
python -m RAG build                          # with Ollama, and the first honest numbers
python -m RAG search "how is the context window trimmed"
```

Phase C is `OllamaEmbedder`, batching, retries, the `integration` marker and the
ten questions of the investigation measured with a real model. The store, the
index and the commands do not change: that is what a protocol of three names was
for.
