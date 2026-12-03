# The failure that comes in the body of a 200 — the retry does not cover it

**The issue is [#127](https://github.com/KostiantynBushko/agent-torvalds/issues/127).**
The first occurrence of the same failure is
[#85](https://github.com/KostiantynBushko/agent-torvalds/issues/85).

The model server carried a failure **in the body of a successful response**,
and the agent did not send the request again.  The run ended there, the
session was torn down, and the work that was in progress went with it.

This report is the evidence: what the failure looks like, what the rule of
the retry decides about it, and how many times the request is sent.  Every
number below was measured with the probe that sits next to this file.

```bash
python investigate/ollama-body-error-retry/probe_body_error_retry.py
```

The probe is **read-only**.  It writes nothing into the repository, it
changes no configuration, and it talks to **no server**: the model server
is replaced by a fake client that fails the way the real one failed.

---

## 1. What the failure looks like

The Ollama client raises the error of the body of a 200 with the status it
defaults to:

```python
# ollama/_client.py
async for line in r.aiter_lines():
    part = json.loads(line)
    if err := part.get('error'):
        raise ResponseError(err)          # <- no status code

# ollama/_types.py
class ResponseError(Exception):
    def __init__(self, error: str, status_code: int = -1):
```

So `-1` does not mean "the server answered 500".  It means: **the HTTP
response was fine, and the failure was in the body of a 200.**  The log of
the server and the log of the client agree on the status — `200 OK`.

`components/llm_errors.py::status_code_of()` reads the status only when it
is a positive number, and `-1` is not one:

```python
status = getattr(error, "status_code", None)
if isinstance(status, int) and status > 0:
    return status
```

**The agent therefore sees no status at all for this failure.**

```
  the failure              : ResponseError: Internal Server Error (ref: 011659c9-ce15-4aa2-8cac-99720f4e7240) (status code: -1)
  the status it carries    : -1
  the status the agent sees: None
  a connection failure?    : False
  a timeout?               : False

  what the operator is told:
    The Ollama server reported an error while it was answering. It said: Internal Server Error (ref: 011659c9-ce15-4aa2-8cac-99720f4e7240)
```

The message names the **local** server, and the fault was on the other
side of the internet: the model was a cloud model behind the local proxy,
nothing was loaded on the machine, and `ollama ps` was empty.  That is the
second point of #85, and it is still open.

## 2. Is the failure worth sending again?

`components/llm_retry.py::is_transient()` decides on the status and on the
class of the failure — **never on what the server said in the body**:

* no status, and not a permanent status → not a transient status;
* not a connection failure;
* not a timeout;
* → **the request is not sent again.**

```
  the failure of the report (in the body of a 200) sent again: NO
  the same fault, delivered as a status         sent again: yes
  a local model that wants more memory          sent again: NO
  a connection that never came about            sent again: yes
```

The rule was written for the failure of a **local** model — *"model
requires more system memory"* — which is a condition of the model, and is
said again in exactly the same words on the next attempt.  But the failure
of the upstream is a **fault of the server**, and the only witness that
says so is the text of the body: *"Internal Server Error (ref: …)"*.  The
text is thrown away.

The two failures of the body of a 200 — the transient one of the upstream
and the permanent one of a local model — are told apart by **nothing**.

## 3. How many times is the request sent?

```
  --- the failure of the report ---
  the request failed         : Internal Server Error (ref: 011659c9-ce15-4aa2-8cac-99720f4e7240) (status code: -1)
  requests sent to the server: 1
  the request answered       : False

  --- the same fault, delivered as a status ---
  requests sent to the server: 2
  the request answered       : True
```

**The same fault, delivered as a status, is sent again and the run
answers.**  The only difference between the two is the way the server
carried the failure.

The probe prints one line of log before the first section — the retry
announces itself — and nothing else changes.

---

## What has to change

1. **The rule of the retry has to read the body of the failure.**  A failure
   that says *"Internal Server Error"* — with a status or without one — is a
   fault of the server, and the request is worth sending again.  A failure
   that says *"model requires more system memory"* is a condition of the
   model, and it will be said again.
2. **The message has to name the backend that failed.**  The request reached
   the provider, and the advice that points at `ollama ps` sends the operator
   to the machine for a failure that happened elsewhere.  (The second point
   of #85.)
3. **The tests have to hold both**: the body error of the upstream is sent
   again, and the body error of a local model is not.

The change is not made here.  This branch carries the evidence and the
probe; the fix belongs on a branch of its own, with its own tests.

---

## The environment

| | |
| :--- | :--- |
| Ollama | `ollama serve` on 127.0.0.1:11434, serving as a proxy for the cloud model |
| model | `minimax-m3.1-flash:cloud` |
| the failure | `Internal Server Error (ref: 011659c9-ce15-4aa2-8cac-99720f4e7240) (status code: -1)` |
| the branch | `components/llm_retry.py` and `components/llm_errors.py` are the same on `master` and on the branch the session ran on — the defect is on `master` |
