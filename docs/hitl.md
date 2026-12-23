# The Human-in-the-Loop

The agent can be told **no**.  When the model answers with a question — a
choice to make, a destructive operation to approve, a secret it cannot
know — the agent stops, the question reaches the operator, and the run
waits for the answer.  Nothing happens on the strength of the model's own
guess.

The wait is **without a limit** by default: `-1` means the agent waits as
long as the human needs, and never falls back to a default answer on a
timer.  A scripted run, or a machine with nobody in front of it, shortens
the wait or switches the machinery off entirely.

---

## Table of Contents

1. [Quick start](#1-quick-start)
2. [The commands](#2-the-commands)
3. [The `\question` command — a predefined test](#3-the-question-command--a-predefined-test)
4. [The manual test — the question of the agent and the password of root](#4-the-manual-test--the-question-of-the-agent-and-the-password-of-root)
5. [Timeout semantics](#5-timeout-semantics)
6. [Where the settings live](#6-where-the-settings-live)

---

## 1. Quick start

```bash
# The loop as it starts: the question is asked in the terminal, and the
# agent waits for the answer for as long as it takes.
python agent-torvalds-mw.py

# Nothing is asked: the agent behaves like a plain FunctionAgent.
python agent-torvalds-mw.py --no-hitl

# Sixty seconds to answer, then the default answer stands.
python agent-torvalds-mw.py --hitl-timeout 60 --hitl-default-answer no

# The question drawn in a whiptail dialog instead of on the console.
python agent-torvalds-mw.py --hitl-method whiptail
```

The flags are the same on `agent-torvalds.py`, and they are listed with the
rest of the command line in [Running the agent](../README.md#running-the-agent).

---

## 2. The commands

The machinery can be read and moved by the operator while the run happens:

| Command | What it does |
|---|---|
| `\hitl-status` | Show the current state of the Human-in-the-Loop |
| `\toggle-hitl` | Turn it on or off |
| `\hitl-on` | Turn it on |
| `\hitl-off` | Turn it off |

`--hitl-no-runtime-toggle` (or `TORVALDS_HITL_RUNTIME_TOGGLE=false`) takes
these four commands away, for an agent whose setting the operator may not
change from the console.

---

## 3. The `\question` command — a predefined test

The `\question` command asks a **predefined** question through the
Human-in-the-Loop.  It is a test of the HITL path itself: **no tool is
run** and the model is never called, so a failure of the command says
something about the HITL machinery and nothing about the model or the
tools.

| Command | What it does |
|---|---|
| `\question` | Ask the next predefined question — the bank is walked in turn. |
| `\question <id>` | Ask that exact question: `text-01`, `yesno-01`, `menu-01`, `password-01`. |
| `\question list` | List the predefined questions. |

The bank holds one question per input type — `text`, `yesno`, `menu` and
`password` — so a run of the command covers every kind of prompt the
HITL path can produce.  The question travels the **real** path: it is
rendered by the event consumer and the answer is collected by the input
module, exactly as the answer of an agent question is.

The answer is **processed** against what the question asked for — a
yes/no is normalised to `yes` or `no`, the answer of a menu is checked
against the choices — and the outcome is reported:

```
# HITL question — `yesno-01`

Shall I continue with the deployment?

| | |
|---|---|
| Input type | `yesno` |
| Answer | yes |
| Timed out | no |
| Tools run | none |
```

Two rules the command holds to:

* **a timeout is never reported as an answer** — the report says
  "nobody answered" when the wait ended without one;
* **a secret is never echoed** — the passphrase of a `password` question
  does not appear in the report.

The answer is *not* written into the conversation memory: the command is
a test of the machinery, and a test answer must not become the context
of the next turn of the agent.

When the Human-in-the-Loop is off (`\hitl-off`), the command asks
nothing and says so.

The command lives in `components/hitl_question_command.py`, the bank in
`scripts/hitl_question_bank.py`.

---

## 4. The manual test — the question of the agent and the password of root

The probes under `investigate/` measure the hidden typing **for** the
operator: they render the TUI into a buffer of their own and measure it
there.  The script below puts the operator in front of the thing and
asks *do you see it?*

```bash
# The whole test: the question of the agent, then the password of root
python scripts/manual_hitl_privilege_test.py

# One part at a time
python scripts/manual_hitl_privilege_test.py hitl
python scripts/manual_hitl_privilege_test.py privilege

# The password asked on the terminal instead of in the window
python scripts/manual_hitl_privilege_test.py --privilege-mode sudo

# The questions of the bank
python scripts/manual_hitl_privilege_test.py --list
```

It drives the **real** components — the layout, the panels, the reader
and the input module of the TUI, and the `execute_shell_command` of the
Linux toolkit behind its privilege gate:

| Part | What the operator does | What is measured |
|---|---|---|
| the question of the agent | the real TUI is drawn, and the answer is typed into its footer | the answer arrives; the typed text is on the screen; the answer line is not cropped away; the terminal echoes again afterwards |
| the password of root | a `sudo` command is run, and polkit asks for the password **in a window** of the desktop | the window opened; the terminal echoed again afterwards |

The two questions are not the same thing: the question of the agent is
asked *in the terminal* — the TUI draws what the operator types, so the
text has to be on the screen — while the password of root is asked *in a
window*, and the terminal is not involved in it.  What they share is the
state of the terminal: an application that owns the screen switches the
echo off, and that state belongs to the **terminal**, not to the
process.

The exit code is 0 when every check holds.

---

## 5. Timeout semantics

The default timeout is **`-1`**, which means **no timeout**.

| Value | Meaning |
|---|---|
| `-1` (default) | **No timeout** — wait for the user indefinitely. |
| `0` | Expire immediately (useful for scripted runs). |
| `n > 0` | Wait at most *n* seconds, then use the default answer. |

The value is configured with `--hitl-timeout` or the
`TORVALDS_HITL_TIMEOUT` environment variable, and it applies uniformly to
the agent question, the console/whiptail prompt and the multi-window TUI.
The fallback is `--hitl-default-answer`, the empty string by default.

---

## 6. Where the settings live

| Setting | Flag | Environment variable | Default |
|---|---|---|---|
| on or off | `--no-hitl` | `TORVALDS_HITL_ENABLED` | `true` |
| the input method | `--hitl-method` | `TORVALDS_HITL_METHOD` | `console` |
| the timeout | `--hitl-timeout` | `TORVALDS_HITL_TIMEOUT` | `-1` |
| the fallback answer | `--hitl-default-answer` | `TORVALDS_HITL_DEFAULT_ANSWER` | `""` |
| the runtime commands | `--hitl-no-runtime-toggle` | `TORVALDS_HITL_RUNTIME_TOGGLE` | `true` |

The flag wins over the environment variable, and both win over the
configuration file — `[hitl] enabled`, `method`, `timeout`,
`default_answer`, `runtime_toggle`.  The order of things is in
[`docs/configuration.md`](configuration.md); the modules behind the
machinery are `components/hitl_agent.py`,
`components/hitl_question.py`, `components/hitl_events.py`,
`components/hitl_runtime_toggle.py` and `components/hitl_timeout.py`.
