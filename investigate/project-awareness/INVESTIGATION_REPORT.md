# Investigation Report: what does the agent actually know about the project it works in, and what would it cost to know more?

The operator asked for an agent that is aware of the project it is working
in — its structure, its patterns, its conventions — and suggested a RAG
system, so that the agent does not have to read the project again for
every question.

This report measures the two sides of that sentence.  What the agent is
told today, and what the project costs to read.  Then it measures what an
index would cost to build and to query, so the proposal that follows
(`docs/proposals/project-aware-agent.md`) can be judged on numbers rather
than on the appeal of retrieval.

**Probe:** [`probe_project_awareness.py`](probe_project_awareness.py) —
read-only, prints every number below.  It writes nothing, starts no
service and calls no model; the run can be repeated.

```bash
python investigate/project-awareness/probe_project_awareness.py
python investigate/project-awareness/probe_project_awareness.py --chunk-chars 1000 --overlap 100
python investigate/project-awareness/probe_project_awareness.py --exclude investigate/ --exclude tests/
```

---

## 1. The question

Three questions, in the order that matters:

1. **What is the agent told about a project today, before it reads
   anything?**  This is the free channel — the system prompt — and it is
   the one the operator never sees.
2. **What does the project cost to read?**  A listing, a file, the whole
   tree.  Without this denominator, "the agent should read the project"
   is not a statement about anything.
3. **What would an index cost** — to build, and per question — and does
   it beat reading?

The measurement of the third question is the one that decides the design.
An index that costs more per question than the file it replaces is an
index that exists to be pointed at, not to be used.

The project measured is this one: `agent-torvalds`, at the commit where
the investigation was made.  The numbers of another project will differ;
the ratios will not, because they come from the same two hundred files of
code per eight thousand tokens of window.

---

## 2. The measurement

The output of the probe, unedited:

```
==============================================================================
What does the agent pay to know a project?
==============================================================================
project        agent-torvalds
files          717
window         8,192 tokens
estimate       4 characters per token (components/tokens.py)

0. What the agent is told before it reads anything
--------------------------------------------------
the whole system prompt      ~   326 tokens (4.0% of the window)
of which about the project   ~    19 tokens

  the project section, verbatim:
    ### Registered Projects
    - **agent-torvalds** (Python): . [confidence: 1.00]

  and the blocks the engine would fill per turn:
    rendered for a question:  ValueError: Invalid placeholder in string: line 7, col 13
    (the active-project block is 211 characters of template,
     and the orchestrator calls build_system_prompt() without a question,
     so the block is rendered empty on every run)

1. What the project is made of
------------------------------
category     files        bytes     lines     ~tokens
code           301    3,611,457   102,840     901,505
docs           201    2,772,919    65,418     682,775
tests          177    2,383,980    66,509     595,621
config          19       59,411     1,650      14,851
other           19       10,793       221       1,669
-----------------------------------------------------
total          717    8,838,560   236,638   2,196,419

Every character of the project as one prompt, against a 8,192-token window:
  2,196,419 tokens = 268 windows
  one request has one window: the project does not fit, by 268x

2. What an index of it would cost
---------------------------------
chunk size             2,000 characters (~500 tokens)
overlap                200 characters
chunks                 5,159
embedding calls        5,159   (one per chunk, at build time)
characters embedded    8,785,676

one question retrieves 5 chunks = ~2,500 tokens, 30.5% of a 8,192-token window

The build is paid once per change of the project; the retrieval is paid on every
question that asks for it.  The build is the expensive half, and it is not in the
prompt.

3. What the project already says about itself
---------------------------------------------
group                   files    ~tokens   windows
pages at the root           3    110,198    13.45x
docs/                      22     92,998    11.35x
skills (.torvalds/)         5      5,072     0.62x
investigate/              144    405,503    49.50x
other markdown             26     67,954     8.30x
--------------------------------------------------
total                            681,725    83.22x

Not one line of this is in the system prompt today: the prompt carries the name of
the project, its type, a description and a path.  The rest is read when the model
asks for it, one file at a time, by a model that has to know which file to ask for.

4. What the path of today costs
-------------------------------
one code file, the median     ~    1,985 tokens (24% of the window)
one code file, the mean       ~    2,995 tokens (37% of the window)
a listing of every path       ~    7,677 tokens (94% of the window)
the 5 largest code files       ~   86,267 tokens (1053% of the window)

  those files, for the number:
      20,902 tokens  agent-torvalds-mw.py
      19,048 tokens  components/tui/tui_app.py
      17,192 tokens  agent-torvalds.py
      15,159 tokens  toolkits/git-toolkit/operations.py
      13,966 tokens  components/tui/state_bridge.py

A listing says where the files are; it does not say what is in them.  A file that is
opened is paid for the whole run, and then again in the memory of the session.

5. The shape of it, and the map of its names
--------------------------------------------
top level                   files    ~tokens
investigate                   270    651,270
toolkits                      164    424,347
tests                          89    333,784
components                     58    264,185
(root files)                   22    187,351
docs                           22     92,998
chat_manager                   38     92,432
project_manager                12     45,431
scripts                         9     36,158
core                           15     35,194

python files parsed        472
named definitions          10,112
a map of them              ~164,105 tokens (20 windows)

The map is the whole project's names in one text.  It is too big for a prompt and
small enough for a file that a tool searches: it is the middle ground between the
listing, which has no names in it, and the code, which has nothing else.

==============================================================================
Read-only probe: nothing was written, and no model was called.
```

### 2.1 The free channel carries nineteen tokens

The system prompt of the agent is **326 tokens**.  Of those, **19** are
about the project: one bullet, with the name, the type and a path.  The
description and the framework that the workspace file already records
(`.agentworkspace.json`, `metadata.description`, `metadata.framework`) are
loaded by the engine and never make it into the text, because the block
that would carry them is only rendered when the engine is given a
question, and the orchestrator calls `build_system_prompt()` without one
(`agent-torvalds.py:780`, `agent-torvalds.py:1579`).

The same call with a question raises:

```
rendered for a question:  ValueError: Invalid placeholder in string: line 7, col 13
```

`PROJECT_CONTEXT_TEMPLATE` contains `${confidence:.2f}`, and
`string.Template` does not accept a format spec inside the braces.  The
consequence is not a crash of the agent — the question is never passed —
it is that **the per-turn path has never run**, so the defect was never
seen.  A project that is never asked about is a project whose prompt code
is never exercised.

This is the answer to question 1: the agent is told the *name* of the
project and nothing else.  Everything it knows about the structure, it
learned by spending a tool call.

### 2.2 The project does not fit, and this is not a defect of the project

2,196,419 tokens — 268 windows.  The number is not a surprise once it is
written down (717 files, 236,638 lines), but it settles the shape of the
fix: **there is no version of "the agent reads the project" that fits a
prompt.**  Any design that tries is a design that drops 267 of the 268
windows.

The distribution matters as much as the total.  Two thirds of the corpus
is `investigate/` and `tests/` — history and evidence, 1.26M tokens
between them — and neither is what a question about the code is usually
asking.  The corpus the agent needs is smaller than the corpus the
project has, and the index that gets built should be told which is which.

### 2.3 Retrieval is not cheaper than reading one file

This is the number that reshaped the proposal.

| | tokens | share of an 8192 window |
|---|---|---|
| one code file, the median | 1,985 | 24% |
| 5 chunks at 2,000 characters | 2,500 | 30.5% |
| 5 chunks at 1,000 characters | 1,250 | 15.3% |
| the listing of every path | 7,677 | 94% |
| 5 chunks at 4,000 characters | 5,000 | 61% |
| the 5 largest code files | 86,267 | 1053% |

At the chunk size that a text splitter reaches for by default — two
thousand characters, five results — **one retrieval costs more than
reading one median file.**  So the case for the index cannot be "it saves
tokens per question".  It does not.

The case is the three things the table does not show:

* **Which file.**  The reading path needs the name of a file to start.
  The listing that would give the name costs 7,677 tokens, 94% of the
  window, and it carries no content at all.  The agent pays the listing
  *and then* the file.
* **The wrong file.**  A guess costs 1,985 to 20,902 tokens and answers
  nothing, and the guess is made by a model that has never seen the tree.
  One avoided wrong file pays for four retrievals.
* **The second read.**  A file that is opened is paid for the whole run,
  and then again on every request after it, because `finalize()` writes
  the scratchpad into the memory of the session.  A retrieved chunk is
  paid once, and only when the question asked for it.

The build is the other half, and it is not in the prompt: **5,159
embedding calls** for the whole project at the default chunk size, 10,033
at a thousand characters.  That is one pass of `nomic-embed-text` over 8.8
MB, paid on the first run and then incrementally.

### 2.4 The middle ground nobody built

The symbol map — one line per definition, `path:line name` — is 10,112
definitions in **164,105 tokens**, twenty windows.  Without `investigate/`
and `tests/` it is 5,203 definitions in **82,921 tokens**, ten windows.

It is too big for the prompt and small enough to be a file that a tool
searches.  It answers the question that a text index answers worst
("where is this thing defined") exactly, without an embedding, without a
model and without a vector store — a grep, on a file that the project
generates.

The skills already prove the pattern works at this scale: five skill
bodies, **5,072 tokens**, 0.62 of a window, written by the project, read
on demand, and they are the only part of the project's self-description
that the agent reaches deliberately.

---

## 3. The root cause

The agent is not unaware of the project because nobody wrote the feature.
It is unaware because the feature has **one channel and that channel is
one line**:

1. The prompt carries the name, the type and the path — 19 tokens — and
   the code that would carry more has never run (the `ValueError` above,
   hidden by the fact that the orchestrator never passes a question).
2. Everything else is **pull-only**: the agent must name the file to read
   it, and naming it costs a listing that is 94% of the window, or a
   guess that costs a file.
3. The project's own knowledge — 681,725 tokens of pages, docs, skill
   bodies and investigations — is in the repository and in none of the
   channels the model can reach without a tool call.

So the gap is not "the model is lazy" or "the description is too short".
It is that **there is no cheap way to ask what the project knows**, and
the two mechanisms that exist — the listing and the file read — are both
priced in windows.

---

## 4. The fix

The proposal is [`docs/proposals/project-aware-agent.md`](../../docs/proposals/project-aware-agent.md).
It is three layers, ordered by cost, and the order is the point:

| layer | what it is | cost | answers |
|---|---|---|---|
| **0. the profile** | a generated page about the project — type, layout, entrypoints, test command, the conventions, the five files that matter | ~400–600 tokens of the prompt | "what is this project, and how is a change made in it" |
| **1. the map** | `path:line name` for every definition, a file the project generates | 0 in the prompt, ~83k on disk, one grep per question | "where is this thing" |
| **2. the index** | the RAG: chunks of code and docs, embedded, retrieved by meaning | 5,159 embedding calls once; ~1,250 tokens per question at 1,000-character chunks | "how does this project do X", where X is a concept and not a name |

Layer 0 is the one that closes the gap described in section 3, and it
costs less than a tenth of a window.  Layer 1 is cheap because it needs
no model and no store.  Layer 2 is the one the operator asked for, and it
is worth building — but for the questions the first two cannot answer,
not as a replacement for them.

The defect of section 2.1 is **not** fixed here: it is one line in
`project_manager/prompt_engine.py` and it belongs in its own change with
its own test, not in a document that changes no code.

---

## 5. Verification

The change that follows this report is verified in four ways, and the
report is the specification of the first three:

1. **The probe, re-run.**  `probe_project_awareness.py` grows a table for
   the profile: the profile must stay under 600 tokens, and it must
   mention the layout, the entrypoints, the test command and the
   conventions — the four things section 3 says the agent lacks.
2. **A set of questions with a known answer.**  Ten questions, chosen
   before the change, each with the file that answers it:

   | question | the file that answers it |
   |---|---|
   | where are the tools of a query retrieved? | `agent_tool_retriever.py` |
   | how is the context window trimmed? | `components/context_guard.py` |
   | what does the agent do when the model returns 500 twice? | `components/llm_retry.py` |
   | where does a skill body come from? | `components/skills.py` |
   | how is the type of a project detected? | `project_manager/scanner.py` |
   | which settings are read from the environment? | `components/config.py` |
   | where is the MCP server configured? | `toolkits/mcp-toolkit/config.py` |
   | what writes the log file and rotates it? | `components/file_logging.py` |
   | how does the multi-window console talk to the agent? | `components/tui/state_bridge.py` |
   | where is the CI gate? | `scripts/ci_test_gate.py` |

   The acceptance criterion: **the file is found with one retrieval or one
   map lookup, and one read.**  Today the agent finds it with a listing
   plus reads, or not at all.
3. **The defect, held closed.**  `generate_prompt("hello")` must not
   raise once a project is registered, and a test must call it — a path
   that never runs is a path that never passes.
4. **The regression the suite already carries.**  The change touches the
   prompt, and the prompt is shared by two orchestrators
   (`tests/test_system_prompt_shared.py`, `tests/test_multi_window_parity.py`).

---

## 6. What is *not* in this change, and why

* **No code.**  The operator asked for an investigation and a proposal.
  The probe is the only file that runs, and it is read-only.
* **The `ValueError` is reported, not fixed** — section 2.1.  One line, one
  test, one branch, and it is not this branch.
* **The quality of retrieval is not measured.**  It cannot be, without an
  index and a ground-truth set; section 5 is the ground-truth set, and
  measuring is the first step of layer 2.
* **The latency of the embedding model is not measured.**  The probe
  counts the calls it would take (5,159) and refuses to invent a rate;
  the build must be measured when it is built.
* **Which corpus to index is not decided.**  The evidence says
  `investigate/` (405,503 tokens of pages, 651,270 of everything) and
  `tests/` (595,621) are worth excluding for code questions — 45% of the
  corpus — but that is a product decision for layer 2, not a finding of
  this report.
* **Languages other than Python are not parsed** by the symbol map.  The
  probe parses 472 Python files; the project has no other language that
  matters today.
* **No dependency is added.**  `llama-index`, the Ollama embeddings and
  `PGVectorStore` are already in `requirements.txt`, and the retriever of
  the tools already uses them — the design reuses them and adds nothing.

---

## 7. The recommendation to the operator

**Build layer 0 first, and hold layer 2 until layer 0 and 1 disagree with
it.**

The reason is the table of section 2.3.  The RAG does not save tokens per
question — at the default chunk size it costs more than the file it
replaces.  What it saves is the *search*: the listing that is 94% of the
window, the three wrong files, the second read.  Layer 0 removes the
cheapest part of the problem for less than a tenth of a window (326 →
~900 tokens of prompt), and layer 1 answers the "where is it" half of the
question without a model at all.

What each step costs to accept:

| step | the operator pays | the operator gets |
|---|---|---|
| layer 0 — the profile | ~500 tokens of every prompt, and a generator to write the page | the agent stops asking what the project is; the conventions are in the prompt instead of in a search |
| layer 1 — the map | a build step and a generated file (~83k tokens on disk) | "where is X" answered by grep, without embeddings or a model |
| layer 2 — the index | ~5,200 embedding calls on the first build, a store, an incremental rebuild, ~1,250 tokens per question asked | the questions the first two cannot answer: concepts, behaviour, "how does this work" |
| the defect | one line and one test | the per-turn prompt path exists again, and section 0 of the probe stops printing a `ValueError` |

If a single step has to be taken, it is layer 0 + the defect.  They are
the smallest change to the code and the largest change to what the model
is told.  Layer 2 is the one that will be asked for next, and it will be
cheaper to design after the map exists — because half of what the
operator wants from a RAG is the map.
