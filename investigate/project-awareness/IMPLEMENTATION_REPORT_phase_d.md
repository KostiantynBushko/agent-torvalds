# Implementation Report — phase D of the RAG module

**Status:** implemented, measured on this project, and the promise of phase C's
`status` is now the behaviour of phase C's `build`. A build keeps the vectors it
already has, by the hash of the text of each chunk; a checkout of the project
embeds nothing and writes nothing; one edited file costs the chunks of that file.
**Specification:** [`docs/proposals/rag-module.md`](../../docs/proposals/rag-module.md),
phases of section 12. This report is the evidence for the acceptance of **phase
D** — the incremental rebuild, staleness and status — and for nothing after it.
**Branch:** `feature/rag-phase-a`, which carries the code of phases A to D.

---

## 1. What is in the package

| file | what changed |
|---|---|
| `index.py` | `build()` plans against the manifest of the index that exists instead of an empty one; `_embed()` takes the vectors to carry and returns how many it had to make; `_previous()` reads the old manifest and store, and refuses to carry out of an index that is not the same units; `BuildReport.written` says whether anything was written |
| `cli.py` | a build that wrote nothing prints `untouched` and not `wrote`; the docstring of `_work` no longer claims a build pays for the whole corpus |
| `tests/test_index.py` | two tests that asserted phase B's behaviour rewritten, and four acceptance tests added |

Unchanged: `store.py`, `manifest.py`, `embedder.py`, `corpus.py`, `chunker.py`,
`settings.py`, `errors.py`. The manifest already computed the whole of the
comparison — `IndexPlan.embedded_hashes`, `reused`, `is_noop` — and phase D is the
first build that reads it.

## 2. The numbers, on this project

**A build over the index of the previous phase**, with the package's own source
edited since that index was made:

```
$ python -m RAG build
chunks       6,261 at 1,000 characters with 100 of overlap
embedding    77 calls, 6,184 chunks reused
build        382 files, 6,261 chunks, 77 embedded, 6,184 reused, 1.13s
wrote        .torvalds/project/index
```

| build | embedded | reused | wall |
|---|---|---|---|
| the whole corpus (phase C, and still the first build) | 6,194 | 44 | **53.19 s** |
| over an existing index, 77 chunks of source changed | 77 | 6,184 | **1.13 s** |
| the same tree again | **0** | 6,261 | **0.25 s** — `untouched`, nothing written |
| one file edited (`components/config.py`, a line appended) | **1** | 6,260 | **0.44 s** |
| every `.py` of the project `touch`ed — a checkout's timestamps | **0** | 6,261 | **0.26 s** — `untouched` |
| one file `git mv`ed and `git mv`ed back — a tracked rename | **0** | 6,264 | **0.34 s** each way |

The `touch` row is the one that matters most, and it is the reason the manifest
holds content hashes and not mtimes: `git checkout` rewrites every timestamp in
the tree and changes no content, and a build after one costs nothing.

**The integration half is no longer dominated by the build:** 56.34 s became
**2.92 s**, and the ten questions still score 7 of 10 (4 at rank 1).

## 3. How the carry works, and why it is safe

* **The identity of a chunk is the sha256 of its own text**, and the path is not
  in it. So a paragraph moved from one file to another is free, and a *tracked*
  file renamed — `git mv`, which is what a rename in a repository is — embeds
  nothing: 6,264 chunks carried, 0 calls, 0.34 s, each way round the round trip.
* **The manifest decides what to embed; the store decides what can be carried.**
  `_previous()` returns both, because a hash the manifest knows and the store does
  not hold is a hole — and `_embed()` embeds anything it cannot find a vector for,
  rather than trusting the manifest about it.
* **Nothing is carried out of an index that is not the same units.** A different
  chunk size, overlap, format version or embedder name means the old vectors are
  not comparable, so the build is a full rebuild — which is also the repair. This
  is the same refusal `search()` makes with `IndexIncompatible` and
  `EmbedderMismatch`, from the other side.
* **An unchanged project is not written to at all.** `IndexPlan.is_noop` was
  already computed; a build that finds nothing added, changed or removed returns
  `written=False` and leaves the directory — including `meta.json`'s `built_at` —
  exactly as it was.

## 4. The acceptance of phase D, item by item

| what section 12 asks | result |
|---|---|
| after editing one file, `build()` re-embeds the chunks of that file and no others, and reports both numbers | **1 embedded, 6,260 reused** on `components/config.py`; the offline test counts the texts the embedder was handed, so "no others" is checked against what the embedder saw and not against a number the build computed about itself |
| after a checkout, it re-embeds nothing | **0 embedded, 0 written, 0.25 s**, and the bytes of every file of the index are identical before and after — the offline test compares them |
| after a change of `chunk_chars`, `status()` says `incompatible` and `search()` raises `IndexIncompatible` instead of returning neighbours from another space | `status --chunk-chars 500` prints the reason and exits 2; `search` with that size raises `IndexIncompatible` with the hint "remove the index directory to build it again"; the tests hold both, and one more: a build at the new size makes exactly the calls a build in an empty directory makes, so the carry provably did not happen |

## 5. What the repository needed besides the package

**Two phase B tests had to be rewritten, and it is worth naming why.** They
asserted that a second build re-embeds everything and reports the same numbers as
the first — which was phase B's contract and is the opposite of phase D's. A test
that would have kept passing would have been a test of a behaviour nobody wants.

* `test_a_build_can_be_repeated_and_gives_the_same_numbers` became
  `test_a_second_build_of_an_unchanged_project_embeds_nothing_and_writes_nothing`,
  and it compares the bytes of the index directory before and after, so `written`
  is a claim the test can check rather than a field it trusts.
* `test_a_build_that_dies_leaves_the_previous_index_intact` had to make the
  project move before the second build, because a rebuild of an unchanged project
  now writes nothing and therefore has nothing to interrupt. It also asserts what
  it never did: that after the failed rebuild the old index is still the old
  index — stale, refused by a strict `search`, and answered by a lazy one.

Two phase C tests needed no change; four new ones were added, one of which is the
strongest statement in this report: an index built incrementally over an edited
file and an index built from scratch in an empty directory have
`np.array_equal` matrices. A "reuse" that zeroed a row would still report zero
embedding calls.

## 6. The defect phase C found, closed

Phase C's report ended with a `status` line that lied:

```
next build   would embed 0 chunks and reuse 6,238
```

while the build re-embedded all 6,194. That line now states the work the next
build will do, because the build does what the plan says:

```
$ python -m RAG status      # on a fresh index
changes      0 added, 0 changed, 0 removed, 382 unchanged
next build   would embed 0 chunks and reuse 6,261

$ python -m RAG build
embedding    0 calls, 6,261 chunks reused
untouched    .torvalds/project/index already matches the project
```

It is worth being precise about what fixed it: nothing in `status` changed. The
plan was always right; the build was ignoring it.

## 7. Limits, stated rather than discovered later

* **A no-op build still reads the whole corpus.** 0.25 s on this project: 382
  files hashed to decide that none of them changed. That is the floor, and it is
  the price of the honest answer — an `mtime` check would be faster and wrong.
* **A build that carries anything reads the whole old store.** 19 MB of matrix
  before a single call is made, and it writes 26 MB back. A rename embeds nothing
  and still rewrites the store, because the paths inside it changed: 0.34 s on
  this project, and the next thing to measure on a larger one — `NumpyStore`
  behind a protocol is where that work would go.
* **A plain `mv` in a git repository is not a rename, and this was found by
  measuring it.** The corpus of a git repository is `git ls-files`, so a file
  moved with `mv` becomes untracked and *leaves the corpus* until it is staged;
  the build then embeds its chunks again when it comes back. The experiment that
  produced this paragraph first reported 39 embedding calls for a rename that
  should have cost none, and the cause was the measurement and not the carry. A
  file that is not tracked is not in the project's text, which is the policy
  working as designed.
* **The carry is per chunk, not per file.** Editing one line of a 1,000-character
  chunk re-embeds the whole of that chunk and nothing of its neighbours, which is
  why appending a line to `components/config.py` cost one call and not three.
* **A vector is carried on the strength of the embedder's name.** A model swapped
  behind the same name — `nomic-embed-text` re-pulled at another version — cannot
  be detected, and the index would go on answering. The name is what the format
  records; a model digest would be a better key and is not in this proposal.
* **Nothing here makes retrieval better.** The ten questions still score 7 of 10.
  Phase D makes the index cheaper to keep, not more accurate.

## 8. The first command of phase E

```bash
python -m RAG build                       # 1.13 s after a phase of work, 0.25 s after nothing
python -m RAG search "how is the context window trimmed"
```

Phase E is not this module: the `search_project` tool, the settings of the agent,
the profile's paragraph, the prompt, and the adapter that catches
`ProjectRagError` and hands the model a sentence instead of an exception. It is
another package importing this one, and this proposal ends where the package can
be tested alone — which, after four phases, it can.
