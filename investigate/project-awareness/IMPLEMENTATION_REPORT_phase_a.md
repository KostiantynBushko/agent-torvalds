# Implementation Report — phase A of the RAG module

**Status:** implemented, tested, offline. One package, `RAG/`, one
suite, no dependency added to `requirements.txt`.
**Specification:** [`docs/proposals/rag-module.md`](../../docs/proposals/rag-module.md),
phases of section 12. This report is the evidence for the acceptance of
**phase A** — the corpus, the chunker and the manifest — and for nothing after
it.
**Branch:** `feature/rag-phase-a`, the branch that starts where the
investigation of this proposal ends.

---

## 1. What is in the package

| file | what it is |
|---|---|
| `__init__.py` | the public API: the corpus, the chunker, the manifest, the settings, the errors — and nothing else |
| `settings.py` | `Settings`, frozen, with `from_env()`; the only file that reads the environment |
| `corpus.py` | which files are indexed, and the table of why the others are not |
| `chunker.py` | a character window with line numbers, a hash, and a boundary rule |
| `manifest.py` | content hashes and chunk identities; `plan()`, the whole of the incremental rebuild |
| `errors.py` | the seven typed failures, with a message and a hint each |
| `cli.py` | `build --dry-run` and `status`, offline |
| `__main__.py` | `python -m RAG` |
| `tests/` | `fixtures.py`, `conftest.py` and eight `test_*.py`, all offline |

The store, the two embedders, `ProjectIndex.build()`, `search()`,
`selftest()` and the tool adapter are phases B to E and are **not** here. The
command says so: `python -m RAG build` without `--dry-run` prints
that the store is phase B and exits 2.

## 2. What it says about this project

The numbers below are printed by the commands, at the defaults of the
proposal — 1,000 characters, 100 of overlap.

**Over the tracked files** (`git ls-files`, the mode of a repository):

```bash
python -m RAG build --dry-run
```

| | |
|---|---|
| files | 354 |
| corpus | 4,885,755 characters, ~1,221,439 tokens |
| chunks | **5,963** |
| embedding calls on the first build | 5,919 |
| chunks that cost nothing, their text already queued | 44 |
| reading and chunking | 0.17 s |
| skipped | excluded 361, not_a_file 1 (`wiki`, the submodule), everything else 0 |

The probe of the investigation counted **5,527** chunks for the same tree at
the same sizes. The module reports **5,963**, 7.9% more and inside the ±15%
the acceptance allows, and the difference has one cause: the probe divides
the characters by the step, and the chunker ends a window at the last
newline, blank line or space of its final fifth. The module's own number is
the reference from here on, as the proposal says it becomes.

**Over a working copy** (a walk, because the directory carries no `.git`):

| | |
|---|---|
| files | 385 |
| chunks | 6,201 |
| skipped | excluded 361, **ignored_dir 92**, **denied 1**, the rest 0 |

The numbers of both tables move by a handful of chunks with every paragraph
added to the project, this report and the changelog entry included: the
module indexes the project's own text, and it was measured before they were
counted. The ratio to the probe is the part that stays.

Two things this shows and one it does not:

* the walk indexes 31 files more than the tracking does — an untracked file
  is part of a working copy and not part of a project, and the two modes
  disagree by exactly that;
* the generated directories and `.torvalds/` are counted once each, not once
  per file: a `.venv` of fifty thousand files would otherwise teach the
  operator nothing;
* **`binary`, `too_large` and `unreadable` stay zero, because this project
  has no such file.** The reasons are not unimplemented — the fixture suite
  exercises all nine — they simply do not fire here, and a report that
  invented them to fill the table would be the one thing this module is for
  avoiding.

## 3. The six rules of the contract, and how each was checked

| rule | the test | the evidence |
|---|---|---|
| **R1** — the import brings nothing of the agent | `test_standalone.py`, in a subprocess | `sys.modules` of a fresh interpreter holds none of `llama_index`, `components`, `toolkits`, `agent_tool_retriever`, `project_manager`, `chat_manager` |
| **R2** — nothing offline reaches for the network | `test_no_network.py`, `socket.socket` replaced by a raiser | a full scan, a full chunking, a plan and a manifest written, and `build --dry-run`, with the socket blocked |
| **R3** — no hidden state | `test_settings.py` | no module-level assignment in the package but `__all__`; `os.environ`/`getenv` in `settings.py` and nowhere else; a frozen dataclass |
| **R4** — deterministic | `test_chunker.py`, `test_manifest.py`, `test_corpus.py` | exact chunk counts for content known character by character; the same bytes written twice; two scans equal |
| **R5** — the file system is a parameter | `test_cli.py`, `test_no_private_paths.py` | a dry run leaves the tree exactly as it was; the index stays inside the root |
| **R6** — the suite runs alone | `pytest RAG/tests -q` | 100 tests, 0.37 s, no model, no database, no network |

**Verified by breaking it.** R1 was broken with a deliberate
`import llama_index` in `__init__.py` and R3 with a module-level
`CURRENT_SCAN = {}` in `corpus.py`: the two tests failed naming the offender
(`importing RAG imported ['llama_index']`,
`corpus.py:… CURRENT_SCAN = {}`), and passed again when the lines were
reverted. A check that has never failed proves nothing.

## 4. The acceptance of phase A, item by item

| the proposal asks | what happened |
|---|---|
| `pytest RAG/tests` green offline | 100 passed in 0.37 s, with no Ollama and no Postgres |
| the chunk count reported, within ±15% of 5,527 | 5,959 — 7.8% above, and the number is printed by `build --dry-run` and by `status` |
| the skip table prints with every reason | printed with all nine, in the order of the policy, with zeros where a reason cannot happen; `-v` prints the files and the clause of each |
| `build --dry-run` works and writes nothing | exit 0, and the test asserts the tree is byte-for-byte the same after it |

## 5. What the repository needed besides the package

* `pytest.ini` — `RAG/tests` added to `testpaths`, so that the
  repository suite reaches the module and the CI gate sees it.
* `tests/test_no_stray_test_files.py` — `TESTPATHS` follows `pytest.ini`;
  the rule of that file is that a directory added to pytest's paths is added
  to the check as well, and it refused the suite until it was.
* `CHANGELOG.md` — the entry under *Unreleased*.

No entry was added to `tests/ci_baseline.txt`, and none will be: a new suite
that arrives red and is baselined has defeated the ratchet it was added to.

## 6. Limits, stated rather than discovered later

* **An untracked file is not indexed** in a repository, by design — the
  operator's scratch file is not knowledge. A project in a working copy that
  is not a repository is walked, and then it is.
* **Chunking is textual.** Other languages are indexed as text, not parsed.
  Tree-sitter waits for a measurement that says structure wins (section 13).
* **The cap** (`max_chunks`) is enforced by the command in this phase; the
  `ProjectIndex` of phase B will enforce it for the caller that never passes
  through a command line.
* **`--embedder` is not a flag.** *Amended in phase B:* it is one now —
  section 5 of [`IMPLEMENTATION_REPORT_phase_b.md`](IMPLEMENTATION_REPORT_phase_b.md).
  The embedder is a setting (`TORVALDS_RAG_EMBEDDER`) because the index records
  the name it was built with, and the flag exists so that an operator can build
  a fixture index without exporting a variable. The disagreement this bullet
  worried about is caught by `EmbedderMismatch` on the next search, and the
  question of allowing `hash` outside the tests is still open (section 15.3).
* **The repository suite is red on this machine** — 39 failures, none of them
  in `RAG`, and the same failures appear in a pristine worktree of
  the commit before this change (project-manager confidence scores, the math
  and apt toolkits, the HITL toggle, `pytest-asyncio` missing). The baseline
  of the CI gate is stale for this environment, and this change neither
  causes it nor hides it.

## 7. The first command of phase B

```bash
python -m RAG selftest      # the fixture corpus, offline, one second
pytest RAG/tests -q         # the contract, unchanged
```

The corpus, the chunker and the manifest are what phase B builds the store
on, and the `plan()` that phase B calls is already the whole of the
incremental rebuild — proved here on a `touch`, on a changed line, on a
deleted file and on a changed chunk size, without a vector in sight.
