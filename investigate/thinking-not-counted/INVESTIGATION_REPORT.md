# Investigation Report: the model ended the turn without an answer

**Status:** root cause found and proven by replay. No fix written yet — this
report is the investigation only.
**Reported symptom:** `~/torvald-log/The-model-ended-the-turn-without-an-answer.md`
**Model:** `richardyoung/qwen3.6-27b-abliterated:Q4_K_M` (local, Ollama)
**Failing run:** 2026-12-12, 13:13:46 → 13:21:52, session
`Embedded-Systems-Engineering-001`

---

## 1. The symptom

The operator asked the agent to continue work on a minimal Linux distro. The
agent worked for eight minutes — 29 shell commands, 2 file reads — and then
ended the turn with **no text and no tool call**:

```
13:17:27  Context: 50 messages, 28,739 tokens, 97.6 KB, 40.9% of the 70,214-token window
13:18:45  The model ended the turn without an answer — the agent gives it one more turn.
13:18:45  Context: 52 messages, 28,788 tokens, 97.8 KB, 41.0% of the 70,214-token window
13:21:52  The model ended the turn without an answer for the second time — the run ends.
```

The TUI shows the answer the operator saw:

```
The model ended the turn without an answer — it wrote no text and called no tool.

Its last thought:

> (the thinking is 235841 characters long; the last 4000 of them are shown)
> Let me write.
> Let me write.
> Let me write.        <- 9,655 times in the last turn
```

The agent's own guard worked as designed: it gave the model one more turn, and
the model went silent again, so the run ended. **The guard is not the defect.**
The defect is *why* the model went silent in the first place.

## 2. The measurement that explains everything

The log says the prompt was **28,739 tokens** and the window was **70,214
tokens** — the prompt looked like it fitted with room to spare.

It did not fit. The prompt was **203,307 tokens**.

| | turn 1 (13:17:27) | retry (13:18:45) |
|---|---|---|
| thinking tokens (real, on the wire) | 183,158 | 207,203 |
| text + tool tokens (real) | 20,149 | 20,198 |
| **real prompt size** | **203,307** | **227,401** |
| **what the agent counted** | **23,548** | **23,597** |
| undercount factor | **8.6×** | **9.6×** |
| window the agent asked for | 70,214 | 70,214 |
| **tokens truncated from the front** | **133,093** | **157,187** |

The reconstruction is exact. The prompt of the failing turn is
`messages[4065:4115]` of the session in the chat store, and it reproduces the
logged numbers to the token:

```
turn 1:  23,548 counted + 5,191 tool-schema tokens = 28,739   (logged 28,739)
retry:   23,597 counted + 5,191 tool-schema tokens = 28,788   (logged 28,788)
```

## 3. Root cause

### D1 — the thinking block is not counted in the context

`components/context_guard.py`, `token_text()`:

```python
for block in getattr(message, "blocks", None) or []:
    block_type = getattr(block, "block_type", None)
    if block_type == "tool_call":
        parts.append(str(getattr(block, "tool_name", "")))
        parts.append(str(getattr(block, "tool_kwargs", "")))
    else:
        text = getattr(block, "text", None)      # <-- ThinkingBlock has no .text
        if text:
            parts.append(text)
```

A `ThinkingBlock` stores its content in **`.content`**, not `.text`
(`llama_index/core/base/llms/types.py:1094`). The `else` branch therefore
reads `None` and the thinking is dropped. Measured:

```console
$ .venv/bin/python -c "...token_text(ChatMessage(blocks=[ThinkingBlock(content='Let me write. '*100), TextBlock(text='the visible answer')]))"
token_text()     : 'the visible answer'
thinking chars   : 1400
=> thinking counted in the context? False
```

`token_text()` is the single source of truth for the token count:
`count_tokens()` calls it, `measure_context()` calls `count_tokens()`, and
`select_context_window_split()` calls `count_tokens()`. **Every** context
measurement in the agent is blind to the thinking.

### D2 — the thinking is nevertheless sent to the model

The thinking is not free. `llama_index/llms/ollama/base.py:264` puts it on the
wire:

```python
elif isinstance(block, ThinkingBlock):
    if block.content:
        cur_ollama_message["thinking"] = block.content
```

So the model receives the thinking, the agent does not count it, and the two
disagree by 8.6×.

### D3 — the window is sized from the wrong number, and the server truncates

`fit_context_window()` sizes the window from the undercounted prompt
(28,739 → 70,214 tokens). The real prompt is 203,307 tokens. Ollama keeps the
**most recent** tokens and drops the rest **from the front**. Proven against
the live server with a marker at the front of the conversation:

```console
num_ctx=  2048 -> "NONE\n\nI don't see any marker mentioned in our conversation."
num_ctx= 16384 -> 'ZEBRAFISH-ALPHA-42'
```

What the model actually received in the failing turn — **31 of 50 messages**,
and the ones that were dropped are the ones that matter:

```
  assistant think=  9,047 text='Let me gather the remaining facts in parallel.'
  tool      think=      0 text="{'stdout': '=== framebuffer / console symbols in .config ==="
  ...
  tool      think=      0 text="{'stdout': '=== dummy_console ===\\n=== vgacon console struct ==="

=> user request present in what the model received? False
=> system prompt present?                            False
```

**The system prompt and the user's request were both truncated away.** The
model was left with a fragment of tool output and no idea what it was doing.

### D4 — the model degenerates on the truncated prompt

The model was asked to write a document. With the prompt intact it does
exactly that. With the prompt truncated it produces a repetition loop and
emits the tool call as **raw text inside the thinking block** instead of a
tool call:

```
msg 4115  thinking 89,881 chars   "Let me write." x 2,985   text block: 0 chars
msg 4117  thinking 235,852 chars  "Let me write." x 9,655   text block: 0 chars
```

Both turns have an **empty text block** and **no tool-call block** — the tool
call is sitting in the thinking as text (`</invoke name="execute_shell_command">`).
That is exactly what `_is_silent()` detects: no text, no tool call. The
agent's guard was right; the model had genuinely produced nothing usable.

### D5 — the retry is doomed by the same defect

The retry appends the nudge to the scratchpad and sends the prompt again. The
prompt is now **larger** (227,401 real tokens), so it is truncated even harder
(157,187 tokens dropped). The second turn is more damaged than the first, and
it goes silent too. The run ends.

## 4. Why the guard did not save the run

The context guard was **off** for this run (`context_guard = false` is the
default; the log of 13:13–13:22 contains no `Context guard:` line). That is
correct behaviour — the guard is opt-in.

But the guard would **not** have helped either, because it uses the same
broken counter: `select_context_window_split()` → `count_tokens()` →
`token_text()`. It would have measured the same 23,548 tokens and concluded
the prompt fits.

## 5. The blast radius

The same blind counter is used everywhere the agent reasons about size:

| where | what it decides | file |
|---|---|---|
| `token_text()` | the tokens of a message | `components/context_guard.py:131` |
| `count_tokens()` | the tokens of a prompt | `components/context_guard.py:155` |
| `measure_context()` | the size shown in the log and the TUI readout | `components/context_metrics.py` |
| `select_context_window_split()` | what the guard keeps | `components/context_guard.py:685` |
| `fit_context_window()` | the window asked of the server | `components/ollama_config.py:414` |

The **memory buffer** has the same blind spot, independently: LlamaIndex's
`ChatMemoryBuffer._token_count_for_messages()` counts `str(m.content)`, and
`ChatMessage.content` returns only the `TextBlock` texts. Reproducing
`TrimmingChatMemoryBuffer.get()` on the failing session:

```
the buffer keeps 21 messages (counted 6,924 tokens, limit 10,000)
but their REAL size is 133,337 tokens
=> the buffer holds 13x its limit in real tokens
```

The buffer's own limit is therefore not enforced against the real size of the
history either — and the 21 messages it hands the agent are the ones the
truncation then throws away.

## 6. The evidence, in one place

| claim | how it was proven |
|---|---|
| the thinking is not counted | `token_text()` on a `ThinkingBlock` returns only the text block |
| the thinking is sent to the model | `Ollama._convert_to_ollama_messages()` puts it in `message["thinking"]` |
| the prompt was 8.6× bigger than counted | measured on the session in the chat store; reproduces the logged 28,739 exactly |
| the server truncates from the front | marker probe against the live server (2,048 vs 16,384) |
| the truncation dropped the request and the system prompt | the 31 surviving messages contain no `user` and no `system` |
| the model degenerates on the truncated prompt | replay: intact → a proper tool call; truncated → the tool call as text in the thinking |
| the retry is worse | the retry prompt is 227,401 real tokens — 157,187 dropped |

## 7. What is **not** the cause

* **Not** the silent-turn guard. It behaved exactly as designed: one retry,
  then a plain report. The report the operator saw is the correct report of
  what the model did.
* **Not** the model being weak. With the prompt intact the same model, the
  same tools and the same temperature produced a correct tool call.
* **Not** the context guard being off. It is off by default and that is the
  operator's choice; and it would not have helped, because it counts with the
  same broken function.
* **Not** the repetition detector. It watches for repeated *tool calls*; the
  model made no tool call at all.

## 8. Where a fix would go

The single place to correct is `token_text()` in
`components/context_guard.py`: a `ThinkingBlock` must contribute its
`.content`, exactly as it contributes on the wire. That one change makes the
measurement true, and the window, the guard and the readout all follow from
it.

Two things need a decision from the operator before that is written:

1. **The memory buffer.** Its blind spot is in LlamaIndex's
   `ChatMemoryBuffer`, not in this project. The project's own
   `TrimmingChatMemoryBuffer` inherits it. It needs an override that counts
   the thinking.
2. **The window.** With the count corrected, the failing prompt would have
   asked for a window of ~262,000 tokens — the model's advertised maximum.
   The machine has an 8 GB GPU with 6.6 GB already in use. A window that large
   is not free, and the operator may want a cap that trims the prompt
   instead of growing the window.

## 9. Reproducing it

`probe_replay_failing_prompt.py` (this folder) rebuilds the prompt of the
failing turn from the chat store, prints the counted and the real size, and
sends it to the model server twice — once with the window the agent asked
for, once with a window that holds the whole prompt. It reads only; it writes
nothing.

```console
$ .venv/bin/python investigate/thinking-not-counted/probe_replay_failing_prompt.py
prompt messages        : 50
agent-counted tokens   : 23,548
real tokens (wire)     : 203,307
window the agent asked : 70,214
overflow               : 133,093 tokens
```
