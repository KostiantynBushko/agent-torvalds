# Project RAG

The retrieval of a project's code and documentation — the engine, with no caller.

`RAG/` takes the path of a project, builds an index of its text, and answers a
question with the chunks nearest to it.  A chunk is a pointer — `path:first-last`
— and never a substitute for the file: the model reads the chunk, and reads the
file when the chunk is not enough.

The package imports nothing of the agent.  No `llama_index`, no `components`, no
Ollama, no module-level state; everything is an argument.  That is what lets the
whole of it be tested alone, offline, with no model and no database, and it is
the decision `docs/proposals/rag-module.md` argues for.

Two callers exist today, and the engine imports neither: `python -m RAG`, below,
and the `toolkits/project-rag-toolkit/` adapter that hands the agent two tools.

## Quick start

```bash
python -m RAG selftest      # six small files, three known questions, nothing left behind
python -m RAG build         # the index — incremental after the first one
python -m RAG search "how is the context window trimmed"
python -m RAG status        # what the index holds, and what moved since
```

A first build embeds the whole corpus and needs the embedding server.  For an
index with no model at all — the fixture embedder, deterministic and lexical:

```bash
TORVALDS_RAG_EMBEDDER=hash python -m RAG build
```

From Python:

```python
from pathlib import Path

from RAG import ProjectIndex, Settings

index = ProjectIndex(Settings(root=Path("."), embedder="hash"))
index.build()
for chunk in index.search("how is the context window trimmed", k=5):
    print(chunk.location, f"{chunk.score:.3f}")
```

`root` is an argument and never a variable of the environment: a module that
indexes whatever directory it was started in is a module that indexes the wrong
project silently.

## The four commands

| command | what it does | writes |
|---|---|---|
| `build [--dry-run]` | reads the corpus, chunks it, embeds it and writes the index | the index directory |
| `search QUERY [-k N]` | the chunks nearest a question, each with a score and its first 200 characters | nothing |
| `status` | what the index holds, when it was built, which files moved, why it is incompatible when it is | nothing |
| `selftest` | six files in a temporary directory, a build, three questions whose answers are known | nothing |

Exit codes: `0` the work was done, `1` the index is missing or stale when the
command needed it fresh, `2` a failure the module can name — printed as one line
with a hint, and no traceback.

`--dry-run` reads, chunks and plans, and says what a build would cost without
embedding or writing anything: it is the command an operator runs before agreeing
to spend thousands of embedding calls.  `-v` lists every skipped path under its
reason.  `build` and `status` share the three flags that describe an index —
`--chunk-chars`, `--overlap-chars`, `--embedder` — because they answer one
question: does the index on disk match these settings?

What `status` prints, on this repository, before the first build:

```
project      agent-torvalds: 758 files, 9,277,113 bytes
corpus       9,227,307 characters, ~2,306,827 tokens (4 characters each)
chunks       11,289 at 1,000 characters with 100 of overlap
embedder     ollama:nomic-embed-text
embedding    11,212 calls, 77 chunks reused
skipped      excluded 0  ignored_dir 0  denied 0  outside_root 0  symlink_dir 0  not_a_file 1  too_large 0  binary 0  unreadable 0

index        no index at .torvalds/.rag/index
hint         python -m RAG build
```

The counts move with every paragraph added to the project; the token figure is a
ratio of four characters and not a tokenizer, and every table that prints it says
so.  The project is named by its directory name and never by its path.

## The corpus

Which files are indexed is decided once, explicitly, and reported — a corpus that
silently leaves a file out is a corpus whose answers cannot be explained:

- a git repository contributes its **tracked** files (`git ls-files`), because the
  project's own opinion of what belongs to it is a better corpus than everything a
  walk would pick up; a plain directory is walked instead.
- `.gitignore` is parsed in neither case: the exclusions and the deny-list are the
  whole policy, because a policy that reads `.gitignore` is a policy that differs
  between a git root and a plain directory.
- the deny-list is absolute, wherever the patterns appear: `.env` and `.env.*`,
  `*.pem`, `*.key`, `*.p12`, `id_rsa*`, any name carrying `credential` or
  `secret`, and anything under `.git/` or `.rag/`.
- the index directory is never inside its own corpus.  It is computed from the
  settings, so an override is excluded too — a store that indexes itself is never
  fresh again.

Every path left out is counted with its reason, and the reasons that did not fire
are printed with a zero, so the table an operator reads is the whole policy:

| reason | what it means |
|---|---|
| `excluded` | matches `TORVALDS_RAG_EXCLUDE`, which is empty unless the caller sets it |
| `ignored_dir` | a generated directory — `.venv`, `__pycache__`, `node_modules`, `.idea`, `.pytest_cache`, `.ruff_cache` — counted once, not per file |
| `denied` | a secret or the history: the deny-list, above |
| `outside_root` | a symlink whose target resolves outside the project — the one way a private path of the machine could reach an index |
| `symlink_dir` | a symlinked directory; not followed, because a walk that follows them can loop |
| `not_a_file` | a git submodule, a socket, a device |
| `too_large` | over `TORVALDS_RAG_MAX_FILE_BYTES` |
| `binary` | a NUL byte in the first 8,192 bytes |
| `unreadable` | a permission error, or bytes that are not UTF-8 |

A file is read once, sorted, and its text kept, so a dry run and a build see the
same bytes.  No absolute path ever enters a chunk, a manifest or a prompt.

## The chunk

A chunk is a **character** window, not a token window, because a character
window is what the budget is expressed in: 1,000 characters is about 250 tokens,
and five of them about 1,250 — 15.3% of an 8,192-token context.

- The window ends at the last blank line, then newline, then space inside its
  final fifth, and the next one starts `overlap` characters before that.  A chunk
  that begins in the middle of a function signature teaches nothing about the
  function.
- `start_line` and `end_line` come from a bisect over the newlines, so a chunk is
  a `path:first-last` pointer into a file the caller can read.
- The identity of a chunk is the sha256 of its own text and nothing else — not its
  path, not its line numbers — so a paragraph moved between files is still the
  same chunk, and the vector paid for it is still its vector.

## The index on disk

```
.torvalds/.rag/index/
├── manifest.json    # the sha256 of every file, and the identity of its chunks
├── meta.json        # the layout version, the embedder, the dimensions, the build time
├── chunks.jsonl     # one chunk per line: path, lines, text, hash
└── vectors.npy      # the N × D float32 matrix, row i belonging to line i
```

`.torvalds/` is the private working folder of the agent and `.gitignore` refuses
it whole, so no checkout can carry an index.  Each file is written through a
`.partial` and replaced; the build writes into `<index>.tmp`, moves the previous
index aside and renames the new one into place, putting the old one back when the
rename fails.  An interrupted build leaves the previous index intact, and an
index being written is never readable as a half-written one.

**A build is incremental.**  It plans against the manifest that exists and carries
the vector of every chunk whose text is unchanged, by the hash of that text.  On
this project: 77 embedded and 6,184 reused in 1.13 s, against 6,194 calls and 53
seconds for the first build; a build over an unchanged tree embeds nothing, writes
nothing and says so.

Nothing is carried out of an index that is not the same units.  Another chunk
size, another overlap, another format or another embedder is a full rebuild — a
vector of 256 dimensions is not a vector of 768 — and a build over one repairs it.

**The store is brute force, and measured.**  `NumpyStore` keeps the matrix and
scans all of it: 5.2 ms for a query over 6,238 chunks of 768 dimensions.  An
approximate index over six thousand vectors is a dependency bought with nothing.
`Store` is a protocol, so a `pgvector`, `sqlite-vec` or LlamaIndex implementation
attaches behind it rather than competing with it.

## The settings

`settings.py` is the only module of the package that reads the environment, and
the only one that knows the names of the variables.

| variable | default | meaning |
|---|---|---|
| `TORVALDS_RAG_CHUNK_CHARS` | `1000` | the size of one chunk, in characters |
| `TORVALDS_RAG_OVERLAP_CHARS` | `100` | how much of a chunk is repeated in the next one |
| `TORVALDS_RAG_TOP_K` | `5` | how many chunks a question retrieves when it does not say |
| `TORVALDS_RAG_EXCLUDE` | nothing excluded | comma-separated prefixes of the paths not to index |
| `TORVALDS_RAG_INDEX_DIR` | `.torvalds/.rag/index` | where the index lives, relative to the root and inside it |
| `TORVALDS_RAG_MAX_FILE_BYTES` | `1000000` | larger files are counted as `too_large` |
| `TORVALDS_RAG_MAX_CHUNKS` | `20000` | the cap that stops a runaway build; `0` is no cap |
| `TORVALDS_RAG_EMBEDDER` | `ollama` | `ollama` for the model, `hash` for the fixture |
| `TORVALDS_RAG_EMBED_MODEL` | `nomic-embed-text` | the model of the embedding server |
| `TORVALDS_OLLAMA_HOST` (then `OLLAMA_HOST`) | `http://localhost:11434` | the address of the embedding server |

`index_dir` must be relative and inside the project: an absolute path, or one
that climbs out with `..`, is refused before anything is read.

`Settings` is frozen and validated in one place, so a build cannot be run with
numbers that disagree.  A caller that has already resolved an address passes it in
and the environment is still read once.

## When it fails

The module **raises** and never decides that a failure is unimportant: the caller
decides, because the caller may as well be a test or a shell as a service.  Every
error carries `message` — one line of what happened — and `hint` — one line of
what to run.

| the failure | when |
|---|---|
| `CorpusError` | the root is not a readable directory, the corpus is empty, or it would make more chunks than the cap allows |
| `IndexMissing` | there is no index where the settings looked |
| `IndexStale` | files changed since the build, and the caller asked for a fresh index |
| `IndexIncompatible` | the index was built with another chunk size, overlap or format |
| `IndexCorrupt` | a file of the index cannot be read, or the three files disagree about the index they describe |
| `EmbedderMismatch` | the caller's embedder is not the one the index recorded |
| `EmbedderUnavailable` | the model is not reachable at the address, after three attempts |

`[]` from a working index and `[]` from a broken one are the same string in a
prompt and different facts to a caller, which is why an empty index, a stale one
and a mismatched one are three errors and not three empty lists.

`search(strict=True)` — the default, and the one the command line uses — refuses
an index that no longer matches the project.  `search(strict=False)` answers and
says how far behind the index is, which is what a conversation wants; that
decision belongs to the caller, not to the engine.

The model is never called where a transport will do: the batching, the retries,
the refusal to retry a 404, a short vector and a refused connection are exercised
offline with `httpx.MockTransport`, and the retry loop catches the client's error
tree rather than `Exception`, because an embedder that swallowed everything would
charge a defect of its own to the operator's server.

## The public API

| name | what it is |
|---|---|
| `ProjectIndex` | the three verbs over one project: `build(dry_run=False)`, `search(query, k=None, strict=True)`, `status()` |
| `open_index(root)` | the index with the embedder it was built with, read from `meta.json` |
| `Settings` | the frozen settings, `from_env(root=…)` |
| `scan_corpus`, `chunk_file`, `chunk_text` | the corpus and the chunker, when a caller wants them alone |
| `Manifest`, `IndexPlan` | the identity of a build, and what the next build would do |
| `NumpyStore`, `Store` | the default store, and the protocol a second one attaches behind |
| `Embedder`, `HashEmbedder`, `OllamaEmbedder` | the protocol of three names, the fixture, and the model |
| the seven errors | above, all of them under `ProjectRagError` |

The model is `nomic-embed-text` over Ollama's batch endpoint, 768 dimensions, 64
texts to a request, three attempts with a short backoff.  The client is imported
inside the method that opens the socket, so a caller that asked for the fixture
never imports an HTTP library.  No new dependency came with any of it.

## Layout

```
RAG/
├── __init__.py     # the public API, and nothing else
├── __main__.py     # `python -m RAG`
├── settings.py     # the one place that reads the environment
├── corpus.py       # which files, and why the others are not
├── chunker.py      # bytes → chunks, with the line numbers
├── manifest.py     # the identity of a build, and the plan of the next
├── store.py        # the matrix, the protocol, and the files of the index
├── embedder.py     # the protocol, the fixture, the model
├── index.py        # the three verbs, `open_index`, `selftest`
├── cli.py          # the four commands
└── tests/
```

## The tests

```bash
python -m pytest RAG/tests -q -m "not integration"   # 159 tests, ~2 s, offline
python -m pytest RAG/tests -q -m integration         # the model, and a build of this repository
```

The offline half needs no model, no network and no database, and it holds six
rules, each with a test that fails when the rule is lost: importing the package
puts nothing of the agent in `sys.modules` (checked in a subprocess, because the
test process is already polluted); no offline path reaches for a socket; the
package holds no module-level state and only `settings.py` reads the environment;
the fixture corpus produces exact chunk counts, which is what makes an edge case
of the chunker testable at all; every path the tests write is a parameter; and the
suite runs alone.

`test_integration.py` is the one file with a model in it: it builds this
repository, asks ten questions whose answers are known, and asserts 7 of 10 in the
top five — the score of the day, so the test says "no worse", not "good".  With
the address pointed at a closed port the offline half stays green and the
integration half skips.

## What is not here

- **Accuracy with the fixture.**  `hash-256` retrieves the files that contain the
  words of the question and nothing else; a conceptual question shares no word
  with the file that answers it, and no offline trick makes a lexical fixture find
  it.  Accuracy is a number with a model in it, and the ten questions are that
  number.
- **A written answer.**  Two callers return locations and text.  Prose that cannot
  be checked against the source is not retrieval.
- **A token counter.**  Four characters per token is a ratio, and the tables say
  so.
- **An approximate index, and a score floor.**  The engine returns the k nearest,
  no fewer.
- **A connection to the agent.**  The engine and the toolkit are a module of their
  own: `agent-torvalds.py`, `agent_tool_retriever.py` and `agent_tool_selection.py`
  do not import either.  Connecting them opens a question this package does not
  answer — whether retrieval belongs in the prompt or behind the retriever.  See
  `toolkits/project-rag-toolkit/README.md`.

The design and its numbers are `docs/proposals/rag-module.md`; the phases that
built it are the RAG entry of `CHANGELOG.md`.
