# Proposal: the RAG of a project, as a module that runs without the agent

**Status:** proposed — no code, no branch, no dependency, no test. This
document is the change.
**Evidence:** [`investigate/project-awareness/INVESTIGATION_REPORT.md`](../../investigate/project-awareness/INVESTIGATION_REPORT.md)
and its probe. The numbers below were re-measured with the corpus this
module would index, not copied from the earlier run.
**Relation to the other proposal:**
[`project-aware-agent.md`](project-aware-agent.md) designs three layers and
puts the index inside a toolkit. This document takes **that layer only**,
gives it a package of its own and a contract of testability, and leaves the
profile, the map and the prompt untouched. Nothing here contradicts the
other document; it splits the part the operator asked to test separately out
of the part that needs the agent to run.

---

## 1. The decision this document asks for

Whether the RAG is built as a **package that can be run, measured and tested
on its own** — `RAG/`, importable without the agent, without
LlamaIndex and without Ollama — or as a feature of the agent, which is how
every other subsystem of this project is built.

That is the whole decision. Everything after this section is the
consequence of answering it "the package", written down before the first
line exists, because testability is cheap to design and expensive to
retrofit: a module that reads the global embedding model of the agent can
never be tested without the agent, and no amount of later refactoring makes
a test suite that needs a language model into a test suite that does not.

The operator asked for a RAG that can be tested separately once it exists.
This proposal is what "separately" means, concretely enough to be checked.

---

## 2. What is true today, and why the RAG cannot live inside the agent

The two facts that decide the shape:

**2.1 The embedding model is a global, written at import time.**

```python
# agent_tool_retriever.py:104 — module level, at import
Settings.embed_model = OllamaEmbedding(
    model_name="nomic-embed-text",
    base_url=get_ollama_base_url(),
)
```

LlamaIndex's `Settings` is process-wide state. A retrieval module that reads
`Settings.embed_model` — the obvious way, and the way the rest of this
project would write it — inherits two properties it did not ask for: it
cannot be imported without the tool retriever (or without setting the global
itself), and it cannot be exercised without an Ollama server on
`localhost:11434`. Its tests then need a model, and a test suite that needs a
model is a test suite that is skipped on the machine that matters.

**2.2 The project cannot be put in a prompt, so retrieval is the only lever
left.**

| | measured |
|---|---|
| the project as one prompt | 2,196,419 tokens — 268 windows of 8,192 |
| what the system prompt says about it | 19 tokens |
| one code file, the median | 1,985 tokens (24% of a window) |
| a listing of every path | 7,677 tokens (94% of a window) |
| the corpus this module would index | **1,211,494 tokens**, 358 files |
| that corpus chunked at 1,000/100 | **5,527 chunks**, 4,845,974 characters |
| 5 results at 1,000 characters | ~1,250 tokens (15.3% of a window) |

Retrieval is not free and is not cheaper per question than one median file —
the investigation settled that. It buys the thing that has no price in
tokens: *which* file, without a listing that costs 94% of the window, and
without the second read of a file that was guessed wrong.

**2.3 So the module is worth building, and it is worth building so that it
can be judged on its own numbers.** A retrieval system whose cost and whose
accuracy can only be observed through the agent — inside a chat session,
against a live model — is a retrieval system nobody will measure.

---

## 3. Goals and non-goals

**Goals.**

1. A package, `RAG/`, that builds an index of a project's code and
   documentation, and answers a query with the chunks that match it.
2. **Importable without the agent.** No import of `components/`, `toolkits/`,
   `project_manager/`, the `agent-*.py` orchestrators — and no import of `llama_index` at
   import time — and none at any time in the offline path.
3. **Testable without a model.** The full suite, and a full build-and-search
   end to end, run with Ollama stopped and no Postgres.
4. **Every number reported.** Chunks, files, embedded calls, reused calls,
   skipped files with the reason, tokens of corpus — printed by the command
   that does the work.
5. **Deterministic by default.** The same tree produces the same chunk
   identifiers and the same counts on two machines and in two runs.
6. **The agent is a caller, not a dependency.** When the agent wants this,
   it imports the module; the module never learns that the agent exists.

**Non-goals.**

- The profile and the symbol map. Separate layers of the other proposal;
  this module does not generate either.
- The prompt, the tool, the settings of the agent, the tool retriever. That
  is the adapter change that follows, and it is not written here.
- Answering in prose. `search()` returns locations and text, always. A
  retriever that writes an answer is a retriever whose mistakes cannot be
  checked against the source.
- An approximate nearest-neighbour index, a vector database server, or a
  watcher of the filesystem. Section 13 argues each of them out.
- Languages other than Python in the *chunking* strategy — the corpus is
  read as text, so other languages are indexed, they are just not parsed.
- Indexing anything outside the project root, ever. Section 10.

---

## 4. The shape: one package, ten files, one command

```
RAG/
├── __init__.py        # the public API — and nothing else in it
├── settings.py        # Settings: frozen dataclass, from_env(), no globals
├── corpus.py          # which files are indexed, and why the others are not
├── chunker.py         # bytes -> chunks, with line numbers
├── manifest.py        # content hash -> chunks; what changed since the build
├── embedder.py        # Embedder protocol, HashEmbedder, OllamaEmbedder
├── store.py           # Store protocol, NumpyStore (default), the file format
├── index.py           # ProjectIndex: build(), search(), status()
├── errors.py          # the typed failures (section 9)
├── cli.py             # python -m RAG build|search|status|selftest
└── tests/
    ├── conftest.py    # a tiny corpus in tmp_path, an index in tmp_path
    ├── fixtures.py    # the corpus: three files, known content, known counts
    └── test_*.py      # section 11
```

**Why `RAG/`, and neither `project_rag/` nor `llamarag/`.** The name has to
survive three facts. The first is that the project is an argument, not an
identity: `build(root=...)` takes any tree, `corpus.py` is the one place that
decides what counts as a project, and `TORVALDS_RAG_*` already names the
settings for RAG and not for a project — so `project_rag` put a caller in the
name of a caller-agnostic engine. The second is that this package may not
import `llama_index`: R1 forbids it and `tests/test_standalone.py` fails the
build if it lands in `sys.modules`, and section 13 records LlamaIndex as the
rejected *core*, kept only as an optional adapter in phase E — so `llamarag`
would name a dependency the module does not have and must not have. The third
is that this directory is the **umbrella over retrieval implementations**, not
one of them: `Embedder` and `Store` are protocols, so a second implementation
(LlamaIndex, `chromadb`, `pgvector`) attaches as a subpackage behind them,
`RAG/llamaindex/`, rather than as a sibling that competes with this one.

On case: PEP 8 asks for a lowercase package and `import RAG` reads to a Python
reader as a class, which is a real cost, paid deliberately. Against it stands
the fact that the acronym is already spelled `RAG` everywhere else in the
project — `TORVALDS_RAG_*`, the prose of every phase document, the
investigation. One spelling of the acronym throughout beats a lowercase
directory that agrees with nothing around it. The day a LlamaIndex adapter
exists, it is *that* file that may carry the library's name, because it is
that file that carries the library.

**Why a top-level package and not a toolkit.** The `toolkits/` directories
of this project are `agent_*_toolkit.py` plus operations, and their job is to
hand `FunctionTool`s to the agent — they import the framework by design. This
module's whole contract is that it does not. The adapter that gives the agent
a `search_project` tool is a change *on top of* this package, and it is
allowed to import anything it likes.

**Why not `components/`.** `components/` is the agent's infrastructure —
config, prompt, console, guard. A module that must not import it does not
belong inside it.

**Why not one file.** Nine concerns, each with a suite of its own: the corpus
rules, the chunk boundaries, the manifest, the vector arithmetic, the store
format, the two embedders, the two commands. The chunker alone is a
specification with a dozen edge cases. A single `RAG.py` of nine
hundred lines is a file nobody tests piece by piece, which is the failure
this document exists to avoid.

**The one command the operator runs first** (section 7.9) is
`python -m RAG selftest` — offline, on a fixture corpus, no model,
exit code honest enough for CI.

---

## 5. The contract of testability

Six rules. Each one is a property of the code, and each one has a test that
fails when the property is lost. They are the acceptance criteria of every
phase that follows.

### R1 — Importing the package imports nothing of the agent

`import RAG` must not put `llama_index`, `components`, `toolkits`
or `agent_tool_retriever` into `sys.modules`.

The test is a **subprocess**, because `sys.modules` of the test process is
polluted by everything pytest has already collected:

```python
code = "import sys, RAG; print('\n'.join(sorted(sys.modules)))"
out = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, ...)
for forbidden in ("llama_index", "components", "toolkits", "agent_tool_retriever"):
    assert forbidden not in out.stdout.split()
```

Why it is a rule and not a nicety: the first time someone "just" imports
`components.ollama_config` for the base URL, every subsequent test of this
module needs the agent's package tree, its `conftest.py` and its
`db_toolkit_config.yaml`. The base URL comes from `Settings` of the module,
and the adapter passes it in.

### R2 — No test touches the network, and no code path requires it

The offline suite runs a full `build()` and a full `search()` with
`socket.socket` replaced by a class that raises `AssertionError`. If a single
call reaches for a connection, the test fails with the traceback of the
caller, not with a timeout.

`OllamaEmbedder` is therefore **never constructed** by the offline suite —
not imported at module level either (the import lives inside the class
method that uses it), because `httpx`/`ollama` clients reach for a socket in
their constructors in some versions, and a constructor that connects is a
constructor that cannot be tested.

### R3 — No hidden state

No module-level singleton, no `Settings.embed_model`, no "current index"
variable, no environment read at import time. Everything is an argument:

```python
index = ProjectIndex(root=Path("."), embedder=OllamaEmbedder(), settings=Settings.from_env())
```

The test is structural and cheap: a grep of the package for `^[A-Z_]+ =` at
module level, and for `os.environ` outside `settings.py`. Two files may read
the environment — `settings.py` and `cli.py` — and nothing else may.

### R4 — Deterministic by default

`HashEmbedder` is a *test* embedder, specified in section 7.4: a lexical,
hash-based vector with no model, no randomness and no version drift. With it,
a chunk count, a chunk identifier and a retrieval order are the same on every
machine and in every run. The suite asserts **exact** counts, which is what
makes the chunker's edge cases testable at all.

No test asserts elapsed time. The build may report it; nothing may depend on
it.

### R5 — The file system is a parameter

Every test writes to `tmp_path`. The only directory the module writes to is
`Settings.index_dir`, and the test asserts that a build on a fixture corpus
leaves the rest of `tmp_path` untouched (a listing before and after, equal).

### R6 — The suite runs alone

```bash
pytest RAG/tests -q          # the module's own suite
```

works from a clean checkout with no Ollama, no Postgres and no network, and
it is also reached by the repository suite because `RAG/tests` is
added to `testpaths` in `pytest.ini`. Its `conftest.py` does **not** import
the root `conftest.py`, and the module's tests import the module, not the
project.

**The CI gate.** `scripts/ci_test_gate.py` fails the build when a failure
appears that is not in `tests/ci_baseline.txt`. This suite has **no entry in
that baseline, and never gets one**: a new suite that arrives red and is
baselined has defeated the ratchet it was added to.

---

## 6. The public API

Small, and the same on the first day as in phase D.

```python
from pathlib import Path
from RAG import ProjectIndex, Settings, Chunk, BuildReport, IndexStatus

index = ProjectIndex(root=Path("."), embedder=OllamaEmbedder())
report: BuildReport = index.build()                  # or build(dry_run=True)
hits: list[Chunk]    = index.search("how is the context window trimmed", k=5)
state: IndexStatus   = index.status()
```

| type | fields |
|---|---|
| `Chunk` (frozen) | `path` (relative, POSIX), `start_line`, `end_line`, `text`, `hash`, and `score` once retrieved |
| `BuildReport` | `files`, `chunks`, `embedded`, `reused`, `skipped: dict[str, int]`, `corpus_chars`, `corpus_tokens`, `elapsed` |
| `IndexStatus` | `exists`, `built_at`, `files`, `chunks`, `embedder`, `chunk_chars`, `stale_files: list[str]`, `incompatible: str \| None` |

`Chunk.path` is **relative to the root**, always, and that is a rule of the
type, not of the caller (section 10).

Two module-level conveniences, because a tool adapter should not have to know
the class:

```python
def open_index(root: Path = Path("."), *, embedder=None, settings=None) -> ProjectIndex
def selftest(*, verbose: bool = False) -> bool   # offline end-to-end, section 7.9
```

`open_index` with `embedder=None` reads the embedder the index was built with
and raises `EmbedderMismatch` if the caller's embedder disagrees with it —
the failure mode that otherwise returns confident nonsense (section 9.2).

---

## 7. The pieces

### 7.1 `settings.py` — one frozen dataclass, read from the environment

| field | env | default |
|---|---|---|
| `root` | — (an argument, never an env var) | `.` |
| `chunk_chars` | `TORVALDS_RAG_CHUNK_CHARS` | `1000` |
| `overlap_chars` | `TORVALDS_RAG_OVERLAP_CHARS` | `100` |
| `top_k` | `TORVALDS_RAG_TOP_K` | `5` |
| `exclude` | `TORVALDS_RAG_EXCLUDE` (comma-separated prefixes) | `tests/,investigate/` |
| `index_dir` | `TORVALDS_RAG_INDEX_DIR` | `.torvalds/project/index` |
| `max_file_bytes` | `TORVALDS_RAG_MAX_FILE_BYTES` | `1000000` |
| `max_chunks` | `TORVALDS_RAG_MAX_CHUNKS` | `20000` |
| `embedder` | `TORVALDS_RAG_EMBEDDER` | `ollama` |
| `embed_model` | `TORVALDS_RAG_EMBED_MODEL` | `nomic-embed-text` |
| `ollama_base_url` | `TORVALDS_OLLAMA_HOST`, then `OLLAMA_HOST` | `http://localhost:11434` |

The last two rows are the only overlap with the agent, and it is deliberate
and one-directional: the module **reads the same variable names** the agent
already documents in `components/ollama_config.py`, but computes them itself,
so that R1 holds. When this module is wired into the agent (a later change),
the agent passes its own resolved value in, and the environment is read in
one place.

`Settings` is frozen. A test asserts that mutating a field raises, because a
settings object a caller can change mid-build is a build that cannot be
reproduced.

### 7.2 `corpus.py` — which files, and why the others are not

The question a RAG answers badly is "which of the 717 files", and the corpus
is where that is decided — once, explicitly, and reported.

**Selection.** When the root is a git repository, `git ls-files -z` (tracked
files only: an operator's scratch file is not knowledge). Otherwise a walk.
A `.gitignore` is not parsed in either case; the deny-list and the
exclusions are the whole policy, because a policy that reads `.gitignore` is
a policy that differs between a git and a non-git root.

**Skips, each counted and each reported by `status` and `--dry-run`:**

| reason | rule |
|---|---|
| `excluded` | matches one of `Settings.exclude` prefixes (`tests/`, `investigate/` by default) |
| `denied` | `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `id_rsa*`, `*credential*`, `*secret*`, `.git/`, `.torvalds/` |
| `binary` | a NUL byte in the first 8,192 bytes |
| `too_large` | larger than `Settings.max_file_bytes` |
| `ignored_dir` | `.venv/`, `__pycache__/`, `node_modules/`, `.idea/`, `.pytest_cache/`, `.ruff_cache/` |
| `unreadable` | decoding failure, permission error |

**Symlinks.** Resolved, and **not followed when the target is outside the
root** — the test is `target.is_relative_to(root.resolve())`. A link that
leaves the project is the one way a private path of the machine reaches an
index; it is the first rule in section 10 and the first test in
`test_corpus.py`.

**Why the default excludes `tests/` and `investigate/`:** they are 45% of
this project's tokens and rarely the answer to a question about the code. It
is a default, not a policy — the setting exists, and section 15 asks the
operator to confirm it.

### 7.3 `chunker.py` — 1,000 characters, 100 overlap, boundaries at newlines

The unit is a character window, not a token window, because a character
window is what the probe measured and what the budget is expressed in:
1,000 characters ≈ 250 tokens, five of them ≈ 1,250 tokens, 15.3% of an 8,192
window. At the 2,000-character default of a LlamaIndex splitter, one
retrieval costs **30.5%** — more than the median code file it replaces.

**Boundaries.** A window ends at the last `"\n\n"` (then `"\n"`, then a
space) inside its final 20%, and the next window starts `overlap` characters
before the end. A chunk that begins in the middle of a function signature is
a chunk that teaches the model nothing about the function.

**Line numbers.** The chunker keeps the offsets of every window, and
`start_line`/`end_line` come from a `bisect` over the newline offsets of the
file. That is what lets the agent read the *file* at the location a chunk
names — the returned chunk is a pointer, not a substitute.

**Invariants, each a test:**

- no chunk longer than `chunk_chars`;
- every character of a file appears in at least one chunk (no silent gaps);
- chunks are ordered and non-overlapping in their *starts*;
- the concatenation of the windows covers the file;
- a file shorter than `chunk_chars` is one chunk, with its real line range.

**Why not tree-sitter.** A grammar per language is a dependency, a build step
and a matrix of versions, and `requirements.txt` has none of it. The
investigation's own acceptance set (the ten questions) does not need
syntactic chunks; it needs the right file. If phase C measures that retrieval
loses to structure, tree-sitter becomes a phase of its own with its own
measurement — not a decision taken before the first number exists.

### 7.4 `embedder.py` — a protocol, a fixture, and the real thing

```python
class Embedder(Protocol):
    name: str          # recorded in the index and compared on open
    dimensions: int
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...
```

**`HashEmbedder`** — the fixture, and the reason the offline suite can prove
anything:

```
name = "hash-256"
tokens   = re.findall(r"[a-z0-9_]{2,}", text.lower())
vector   = [0.0] * 256
for t in tokens: vector[blake2b(t.encode(), digest_size=8) % 256] += 1.0
vector  /= ||vector||  (zero vector if the text has no tokens)
```

Deterministic across runs, machines and Python versions (`blake2b` is a fixed
algorithm), no dependency beyond `hashlib`, and **lexical by construction**:
it retrieves the files that contain the words of the query. It is not a
retrieval strategy and the document says so in the module docstring — it is a
fixture that makes the machinery measurable, and it is exactly as good as the
tests need it to be.

**`OllamaEmbedder`** — the real one: `nomic-embed-text`, 768 dimensions, the
same model the agent's tool retriever already uses, batches of 64, one HTTP
call per batch, three retries with a short backoff, and a typed
`EmbedderUnavailable` when the server is not there. The client is imported
**inside** the method that needs it (R2).

`name` is `"ollama:nomic-embed-text"`. Recorded in the index. Compared on
open. A mismatch is a refusal, not a re-embed (section 9.2).

### 7.5 `manifest.py` — content hashes, and the mtime that lies

For each file: `sha256` of its **bytes**, and the list of its chunks
(`hash`, `start_line`, `end_line`). The index is the union of those lists.

- **Changed** = a content hash that is not in the manifest, or is different.
- **Reused** = a content hash that matches — its chunks are re-embedded by
  nobody.
- **Deleted** = a manifest entry with no file.

`mtime` is rejected outright, and the reason is in this repository's own
history: a `git checkout` rewrites every timestamp and changes no content,
and a `touch` changes the timestamp of nothing that matters. A git blob
hash is the other candidate and it is the same information — declined
because it costs a subprocess and fails outside a git root, and the content
hash does neither.

Also in the manifest: `format_version`, `embedder.name`, `chunk_chars`,
`overlap_chars`. A manifest that does not match the running settings is
**incompatible**, not stale — different chunk sizes produce different chunks
for the same file, and "reuse" across them is not reuse.

### 7.6 `store.py` — a directory of three files, scanned by brute force

```
<index_dir>/meta.json      # format_version, embedder, chunk_chars, overlap_chars, built_at, counts
<index_dir>/manifest.json  # path -> {content_hash, chunks: [{hash, start_line, end_line}]}
<index_dir>/chunks.jsonl   # one chunk per line: the text, and its path and lines
<index_dir>/vectors.npy    # float32 [N, D], row i is the vector of line i of chunks.jsonl
```

`NumpyStore` is the default: **brute-force cosine** over an `N × D` float32
matrix. At this project's measured size — 5,527 chunks × 768 dimensions × 4
bytes — the matrix is **17 MB** and one query is 4.2 million multiply-adds,
which is a fraction of a millisecond in `numpy` and two orders of magnitude
below the cost of the HTTP call that produced the query vector. An
approximate index over 5,527 vectors is a dependency bought with nothing
(section 13).

`Store` is a protocol (`add`, `search`, `save`, `load`, `paths`), so that the
Postgres store of the other proposal — and a future `sqlite-vec` — is an
adapter and not a rewrite. None of them is required for the module to work,
and the offline suite never loads one.

The store is written atomically: build into `index.tmp/`, then `os.replace`
the directory. A build interrupted by Ctrl-C leaves the previous index
intact, which is the only behaviour acceptable for a thing the agent may read
while it is being written.

### 7.7 `index.py` — three verbs

**`build(dry_run=False)`** — walk the corpus, chunk, diff against the
manifest, embed only what changed, write the store, return `BuildReport`.
`dry_run` does everything except embed and write, which is the command an
operator runs before agreeing to spend 5,527 embedding calls.

**`search(query, k=None)`** — embed the query with the index's embedder,
scan, return `k` chunks ordered by score. Empty query, empty index, missing
index and incompatible index each raise their own typed error (section 9);
none of them returns `[]` with a shrug, because `[]` from a working index and
`[]` from a broken one are the same string in a prompt and different facts to
a caller.

**`status()`** — whether the index exists, when it was built, how many files
and chunks, which embedder and chunk size, how many files changed since, and
the reason it is incompatible if it is. This is what the agent's
`project_index_status` tool will render later, and it is written now so that
`build`, `search` and the operator all read the same truth.

### 7.8 `cli.py` — the four commands

```bash
python -m RAG build   [--root .] [--dry-run] [--embedder ollama|hash] [--chunk-chars N]
python -m RAG search  "how is the context window trimmed" [-k 5]
python -m RAG status
python -m RAG selftest [--verbose]
```

Output is for a human: counts, the files that were skipped and why, the
tokens of the corpus, and the hits with `path:lines` and a score. `search`
prints the chunk text truncated to 200 characters — the command exists to
show whether the right file comes back, not to paste a file into a terminal.

Exit codes: `0` success, `1` the index is missing or stale when the command
needed it fresh, `2` the module could not do the work (typed error printed as
one line, no traceback unless `-v`).

### 7.9 `selftest` — the operator's one command

Builds a **fixture corpus that ships with the module** (six small files under
`tests/fixtures/`, ~40 lines total), embeds it with `HashEmbedder`, searches
it with three queries whose answers are known, and asserts the expected
files come back in the expected order. Then it deletes what it wrote.

```
RAG selftest
  corpus      6 files, 41 chunks, 1,204 tokens
  embedder    hash-256 (offline, deterministic)
  build       6 files, 41 chunks, 41 embedded, 0 reused, 0.01s
  search      3 queries, 3/3 found in the top 3
  cleanup     removed
  OK
```

It is `True`/`False` and an exit code, so that it can be the smoke test of a
CI job with no model, no database and no network, and so that the operator
can answer "does this thing work at all" in one second, before spending the
first embedding call on a real project.

---

## 8. What it costs, measured

The corpus this module would index on its own project, excluding the two
default prefixes, printed by the probe at the parameters this proposal
chooses:

```bash
python investigate/project-awareness/probe_project_awareness.py \
    --chunk-chars 1000 --overlap 100 --exclude investigate/ --exclude tests/
```

| | |
|---|---|
| files | 358 |
| corpus | 1,211,494 tokens (~4.85 MB of text) |
| chunk size / overlap | 1,000 / 100 characters |
| chunks | **5,527** |
| embedding calls on the first build | **5,527** |
| characters embedded | 4,845,974 |
| vectors on disk (768 d, float32) | ~17 MB |
| one query, 5 results | ~1,250 tokens — 15.3% of a window |
| one query, 3 results | ~750 tokens — 9.2% of a window |
| a listing of the same corpus, for comparison | 3,064 tokens — 37% |
| one code file of the same corpus, the median | 2,554 tokens — 31% |

The build is paid once. After it, the cost of a question is the query
embedding (one HTTP call, ~50 ms on a local Ollama) and a scan the operator
will not notice. The incremental rebuild is the number that matters in
practice, and it is the one the module must report: editing one file
re-embeds the chunks of that file and nothing else — a handful of calls, not
5,527.

**What is not measured here, and must be, in phase C:** the wall time of the
first real build, and the quality of the retrieval against the ten questions
of the investigation. Both are published with phase C, whatever they say.

---

## 9. When it fails — typed errors, and the boundary they define

### 9.1 The errors

```
ProjectRagError
├── CorpusError              # the root is not a directory, is unreadable, is empty
├── IndexMissing             # no index at index_dir
├── IndexStale               # the index exists; N files changed since it was built
├── IndexCorrupt             # a file of the index is unreadable or inconsistent
├── IndexIncompatible        # built with another chunk size, overlap or format version
├── EmbedderUnavailable      # the embedding model cannot be reached (Ollama down)
└── EmbedderMismatch         # the caller's embedder is not the one the index was built with
```

Each carries `message` and `hint` — one line of what happened and one line of
what to run. `IndexStale.hint` names the files; `EmbedderUnavailable.hint`
names the model and the base URL it tried; `IndexMissing.hint` is
`python -m RAG build`.

### 9.2 The mismatch, specifically

An index built with `ollama:nomic-embed-text` and queried with `hash-256`
returns *neighbours that are not near anything* — vectors of different
spaces, silently comparable, confidently wrong. It is the failure a retrieval
system hides best, so it gets a name, a check on every open, and a test:
build with one embedder, search with another, expect `EmbedderMismatch` and
not a list of chunks.

The same check covers `chunk_chars` and `overlap_chars`, through
`IndexIncompatible`: chunks of a different size are not the same units, and
"reusing" them is not reuse.

### 9.3 The boundary with the agent

The module **raises**; it never decides that a failure is unimportant. The
caller decides: the agent's adapter will catch `ProjectRagError` and hand the
model a sentence that says the index is unavailable and how to build it,
because an agent that dies because an optional knowledge layer is missing is
an agent that made a knowledge layer into a dependency. That policy lives in
the adapter, in the change after this one — not here, where the caller may as
well be a test or a shell.

---

## 10. Privacy — Rule 7, and the new surface a store creates

This module copies the project into a store and then hands fragments of that
store to a model. That is a new place for a private path to arrive, so the
rules are stated before the code exists:

1. **Nothing outside the project root is indexed.** The walk starts at
   `root`; a symlink that resolves outside it is not followed (tested).
2. **`Chunk.path` is relative to the root, in POSIX form**, and the type says
   so. An absolute path of the machine never enters `chunks.jsonl`,
   `manifest.json` or a prompt built from them.
3. **No secret is indexed.** The deny-list of section 7.2 is applied before
   anything is read, and every skip is counted and reported — the operator
   must be able to see what was left out and why.
4. **The manifest carries hashes, not mtimes, not modes, not owners.** A
   store that records the account of the machine is a store that publishes
   it the first time it is committed or pasted into an issue.
5. **The index directory is git-ignored** (`.torvalds/` is), and the module
   never writes outside `Settings.index_dir` (tested by R5).
6. **The check is a test, not a promise:**
   `RAG/tests/test_no_private_paths.py` builds an index of a fixture
   corpus and greps the *index files* for the shape of a home directory and
   for the absolute path of `tmp_path`. A generated artifact is a file that
   gets committed, so the module checks its own output the way
   `tests/test_no_user_paths.py` checks the repository.

---

## 11. The tests, and what each one proves

| file | proves |
|---|---|
| `test_standalone.py` | R1 — a subprocess imports the package and `llama_index`, `components`, `toolkits` are absent from `sys.modules` |
| `test_no_network.py` | R2 — a full build and search succeed with `socket.socket` replaced by a raiser |
| `test_settings.py` | defaults, env overrides, frozen-ness, and that only `settings.py`/`cli.py` read the environment |
| `test_corpus.py` | exclusions, deny-list, binaries, oversized files, ignored directories, the symlink that leaves the root, and the counts of each skip |
| `test_chunker.py` | the five invariants of 7.3, and exact chunk counts for fixtures whose content is known character by character |
| `test_manifest.py` | unchanged file → 0 embedded; one changed line → 1 file re-embedded; a `touch` → still 0; a chunk-size change → `IndexIncompatible`; a deleted file → gone from the store |
| `test_embedder.py` | `HashEmbedder` identical across two processes; dimensions declared and respected; batching preserves order; a zero-vector text does not raise |
| `test_store.py` | round-trip; cosine ordering on handcrafted vectors; a truncated `vectors.npy` → `IndexCorrupt`; atomic replace leaves the old index when the build dies |
| `test_index.py` | the three verbs end to end on fixtures; `search` on a missing index → `IndexMissing`; stale → `IndexStale` with the file names; mismatched embedder → `EmbedderMismatch` |
| `test_cli.py` | the four commands, their exit codes and the shape of what they print |
| `test_selftest.py` | `selftest()` returns `True` offline and leaves no file behind |
| `test_no_private_paths.py` | section 10 — the index files carry no absolute path and no home |
| `test_integration.py` | `@pytest.mark.integration` — a real build against Ollama, and the ten questions of the investigation with the real model |

Every test above `test_integration.py` runs **offline, deterministically, and
in under ten seconds**. The integration half is allowed to be slow, allowed
to be skipped, and is the *only* place where a language model appears.

### What cannot be tested without a model — said plainly

`HashEmbedder` is lexical. It proves the machinery; it cannot prove that
"how is the context window trimmed" retrieves `components/context_guard.py`,
because that question shares no word with that path. So the split is:

- **offline:** a query built from a rare identifier finds the file that
  contains it, in the top 3. That is a real property, and it fails when the
  corpus, the chunker, the store or the scoring is wrong — which is the
  majority of the ways this module can be wrong.
- **integration (phase C):** the ten questions of the investigation, the
  four of them conceptual, measured and published. Accuracy is a number with
  a model in it, and no offline trick makes it not be.

A proposal that claimed the offline suite proves retrieval quality would be
lying, and this one does not.

---

## 12. Phases

Each phase is one branch, one pull request, one set of numbers. No phase
begins before the previous one's acceptance is met.

### Phase A — the corpus, the chunker, the manifest (no vectors at all)

`settings.py`, `corpus.py`, `chunker.py`, `manifest.py`, `errors.py`, and
their suites.

**Acceptance:** `pytest RAG/tests` green offline; the chunk count for
this project is reported and lands within the probe's 5,527 at ±15% (the
chunker prefers newline boundaries, so small differences are expected and the
module's own number becomes the reference); the skip table of this project
prints with every reason populated; `python -m RAG build --dry-run`
works and writes nothing.

### Phase B — the fixture embedder, the store, the three verbs

`embedder.py` with `HashEmbedder`, `store.py`, `index.py`, `cli.py`,
`selftest`.

**Acceptance:** `python -m RAG selftest` green, offline, in under two
seconds; `pytest RAG/tests` green with the network blocked; R1, R2,
R3, R5 each held by a test that fails when broken (verified by breaking
them).

### Phase C — the real embedder, and the first honest numbers

`OllamaEmbedder`, batching, retries, the `integration` marker, the ten
questions.

**Acceptance:** a first build of this project, with the wall time and the
number of calls printed; the ten questions measured and published, whatever
the score; `pytest -m "not integration"` still green with Ollama stopped.

### Phase D — incremental rebuild, staleness, status

**Acceptance:** after editing one file, `build()` re-embeds the chunks of
that file and no others, and reports both numbers; after a checkout, it
re-embeds nothing; after a change of `chunk_chars`, `status()` says
`incompatible` and `search()` raises `IndexIncompatible` instead of returning
neighbours from another space.

### Phase E — not this module

The tool (`search_project`), the settings of the agent, the profile's
paragraph, the prompt, the decision to build at session start. Adapter work,
in another package, importing this one. Out of scope here on purpose: this
proposal ends where the package can be tested alone.

---

## 13. The alternatives, and why they lost

| alternative | why not |
|---|---|
| **LlamaIndex `VectorStoreIndex` + `Settings.embed_model` as the core** | the global is written at import time by `agent_tool_retriever.py:104`, so the module cannot be imported, tested or measured without the agent and without Ollama — the exact property the operator asked for. It stays available as an *adapter* behind `Store`/`Embedder` in phase E, lazily imported, where its cost is paid by the agent and not by the suite |
| **`chromadb` or any vector database server** | 5,527 vectors, 17 MB, one process, one user. A server is a second thing to install, upgrade and start before a question can be asked |
| **`sqlite-vec` / `faiss` / an ANN index** | a query over 4.2M float32 multiply-adds is below the resolution of everything above it. ANN is for \(10^6\) vectors; this has \(5.5 \times 10^3\) |
| **one file, `RAG.py`** | nine concerns, one of which (the chunker) is a dozen edge cases. Testability is the goal of the document; a single file optimises against it |
| **inside `toolkits/`, as the other proposal has it** | a toolkit imports the agent's framework by design and cannot run without it. The tool adapter belongs there; the engine does not |
| **inside `components/`** | `components/` is the agent's infrastructure; a module forbidden to import it does not live in it |
| **Postgres (`PGVectorStore`) as the default store** | the dependency is declared and unused, and making it required turns an optional knowledge layer into a boot failure. It stays an adapter |
| **tree-sitter chunking from the start** | a grammar per language, a build step and a version matrix, against a design whose acceptance criteria are about *which file*, not *which lines*. Phase C measures; if structure wins, tree-sitter is a measured change, not an assumption |
| **summarising files with the model at build time** | one call per file, 358 of them, and a summary that drifts from the code with nothing to check it against. Retrieval of the code itself cannot drift |

---

## 14. What this proposal does not claim

- It does not claim retrieval beats reading a file on tokens per question. It
  does not, at these chunk sizes, and the investigation says so in a table.
- It does not claim the index makes the agent smarter by existing. It claims
  the agent stops paying a 3,064-token listing to learn a name.
- It does not claim the quality is known. Phase C measures it and publishes
  it, including if it is poor.
- It does not claim the corpus choice is right. It claims the choice is
  explicit, configurable, and reported.
- It does not promise the agent will use it well. That is the adapter and the
  prompt, in phase E, and it will need its own measurement.

---

## 15. Open questions for the operator

1. **The default exclusions.** `tests/,investigate/` are 45% of this project
   and rarely the answer to a question about the code. Keep them out of the
   corpus, or index everything and filter at query time?
2. **Where the store lives.** `.torvalds/project/index/` inside the project —
   visible, diffable, and one `git add -A` away from being committed — or a
   directory outside the project, keyed by its path, invisible and lost when
   the project moves?
3. **Whether `--embedder hash` is allowed outside the tests.** It is a
   fixture. Allowed in `build` it will eventually be used on a real corpus
   and produce a store that looks fine and retrieves nonsense. Refuse it
   outside `selftest`, or allow it and rely on the recorded name to catch it?
4. **The chunk size.** 1,000 characters is the number the investigation
   argues for (15.3% of a window for five results). It is also a guess about
   the model's tolerance. Does phase C get to change it after the ten
   questions, or is it fixed for the first release?
5. **The cap.** `max_chunks = 20000` stops a runaway build. Is a cap of any
   kind wanted, or is a build that takes an hour the operator's own business?
6. **The `selftest` fixture corpus.** Six small files inside the package, or
   a generator that writes them into `tmp_path` so that nothing in the
   package looks like source that is not?

---

## 16. The first command, when this is implemented

```bash
pytest RAG/tests -q            # the whole contract, offline, no model
python -m RAG selftest         # end to end, one second, no model
python -m RAG build --dry-run  # what a real build would spend
```

Three commands, none of which needs the agent, the network or a model, and
each of which answers a different question: does the contract hold, does the
thing work, and what will it cost.

That is what "testable separately" means, written down before the first line
of it exists.
