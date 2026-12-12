# Proposal: a Windows 11 installer for the Torvalds agent

**Status:** proposed.  Nothing is implemented; this document changes no
code.  The evidence is in section 3, and every claim of it names the file
and the line it was read from.

## 1. The problem

The agent runs on Linux, and the deployment of it is a **bash script**:
`deploy/deploy-torvalds.sh`.  It installs the system packages, the
virtual environment, Ollama with the models, PostgreSQL when it is asked
for, and a starter `.env` — in one pass, on a machine that does not have
Python either.

Windows has none of that.  The script is bash, it uses `apt` and
`dpkg-query`, it bootstraps a `sudo` timestamp, and it writes its log to
`/var/log`.  None of it runs on Windows 11.

What Windows **does** have is a set of things the project already built
for it and never finished:

* the **Windows PowerShell toolkit** (`toolkits/windows-toolkit/`) — six
  operations, loaded only on Windows, and a module of its own with its
  own `pyproject.toml`, like the other twelve;
* the **configuration paths** — `%APPDATA%\torvalds\config.toml`,
  `%LOCALAPPDATA%\torvalds\state.json`, `%APPDATA%\torvalds\mcp.toml`;
* the **platform gates** — the retriever loads the Windows toolkit on
  `win` and the Linux toolkit on `linux`, and the orchestrator asks
  `platform.system()` for the same question.

So the agent is *half* a Windows program: it knows where its files live
and which tools it may use, and it has no way to be installed.

The gap is not "the agent does not run on Windows".  It is that **there
is no way to put it on a Windows machine in one step**, and that two
pieces of the code assume a Unix kernel.

## 2. The goal

A **Windows 11 installation** that:

* puts the agent on a machine in **one step**, the way the bash script
  puts it on a Linux machine;
* installs the **virtual environment and the dependencies** of the agent,
  and the **Ollama server with the models** it needs;
* writes the **`.env`** and the **configuration** where the agent
  already looks for them;
* leaves a machine that **starts the agent** with one command, and that
  **uninstalls** cleanly;
* does not change the agent itself: the Windows work is a deployment
  story, and the code it needs is the code that is already there.

## 3. What the code does today

Every line of this section was read in the working copy, and the
simulation of the Windows behaviour was run against the real modules.

### 3.1 The project is not a distribution

There is **no `pyproject.toml` and no `setup.py` at the root**.  The
project is a checkout with a `requirements.txt`, and the **twelve**
toolkits that are packages of their own — every directory under
`toolkits/` except `MikroTik-RouterOS/` — carry their own
`pyproject.toml`.

There is therefore **no console script** to install, and no
`[project.scripts]` to declare one in.  The two entry points are files:

| the file | what it is |
|---|---|
| `agent-torvalds.py` | the classic console — the orchestrator |
| `agent-torvalds-mw.py` | the multi-window console — the orchestrator and the TUI |

Both end in `if __name__ == "__main__": asyncio.run(main())`, and
neither is importable by name: **a hyphen is not a valid Python
identifier**, so `import agent-torvalds` is a `SyntaxError`.  The
`importlib` machinery reaches the file anyway, which is why the module
loads today — but a console script is generated from an `import`
statement, and the name has to change.

### 3.2 The dependency set installs on Windows

The native dependencies of `requirements.txt` all ship Windows wheels or
are pure Python:

| the dependency | on Windows |
|---|---|
| `psycopg2-binary` | a Windows wheel |
| `pgvector` | pure Python |
| `pygit2` | a Windows wheel |
| `numpy`, `pandas` | Windows wheels |
| `pydantic` | a Windows wheel |
| `asyncssh`, `mysql-connector-python` | pure Python |
| `llama-index-*`, `rich`, `httpx`, `requests` | pure Python |

**`pip install -r requirements.txt` works on Windows 11.**  This is the
single most important fact of the section, and it was not obvious: the
project is a LlamaIndex application with a database driver and a git
library, and it could have been a wall of wheels.

### 3.3 The blocker of the TUI — `os.sysconf`

`core/proc/reader.py:550` and `:551`:

```python
self._page_size = page_size if page_size else os.sysconf("SC_PAGESIZE")
self._clock_ticks = clock_ticks if clock_ticks else os.sysconf("SC_CLK_TCK")
```

`os.sysconf` is **Unix-only**.  It does not exist on Windows, and the
module does not guard it.  The simulation — the real module, with
`os.sysconf` removed — fails at the construction of the monitor:

```
BOOT BLOCKER -> AttributeError: module 'os' has no attribute 'sysconf'
```

The reader is the seam of the process monitor, and the seam is already
right: `ProcfsReader` takes the root of the process filesystem as a
parameter (`core/proc/reader.py:76`), and the monitor takes a reader
(`core/proc/monitor.py:138`).  **The seam exists; the backend does
not.**

Where it bites, precisely:

| the entry point | what it loads | the result on Windows |
|---|---|---|
| `agent-torvalds.py` | **not** `core.proc` — verified: `core.proc` is absent from `sys.modules` after the import | **boots** |
| `agent-torvalds-mw.py` | `core.proc.reader` at import time, through `components/tui/tui_app.py:76` | **boots** |
| `agent-torvalds-mw.py` | `ProcessMonitor()` at `components/tui/tui_app.py:217` | **`AttributeError`** |

So the **classic console works on Windows today**, and the **TUI crashes
when it starts**.  The crash is in the construction of the pane, not in
the import, and it is one line of `os.sysconf`.

### 3.4 The blocker of the signals — `signal.SIGQUIT`

`components/signal_handler.py:94`:

```python
for sig in (signal.SIGINT, signal.SIGQUIT, signal.SIGTERM):
```

`SIGQUIT` **does not exist on Windows** — the module raises
`AttributeError` when the tuple is built.  The same file uses it twice
more, at `:184` and `:222`.

But the finding is smaller than it looks, and the distinction matters:
**`SignalHandler.register()` is never called.**  The only call in the
repository is the one in the docstring of the module itself
(`components/signal_handler.py:25`).  The two orchestrators install
their own handlers instead — `agent-torvalds.py:675` and
`agent-torvalds-mw.py:677` — and they use `SIGINT` and `SIGTERM` only,
and `signal.signal()` works on Windows.

So this is a **latent** defect, not a boot blocker.  It is still a
defect: the module is exported by `components/__init__.py:25`, and the
first caller of it on Windows gets an `AttributeError` instead of a
graceful shutdown.

### 3.5 The blocker of the HITL — `whiptail`

`requirements.txt:2` lists `whiptail>=0.2` as a **hard** requirement.
The package is a pure-Python wrapper that shells out to the `whiptail`
**binary**, which is a program of a Linux distribution (`newt` on
Debian and Ubuntu).

On Windows the `pip install` succeeds — the package is pure Python — and
the binary is absent.  The failure is quiet, and it is quiet in three
places:

* `components/whiptail_password.py:252` probes the binary with
  `["which", "whiptail"]`.  **`which` is not a program of Windows** —
  `where` is.  The call is wrapped in `except Exception`, so it degrades
  to "Binary check failed" and the HITL method reports itself
  unavailable;
* the `import whiptail` is **lazy** — it is inside the methods, not at
  the top of the module — so nothing breaks at import time;
* the default HITL method is **`console`**
  (`agent-torvalds.py:940`), and the console method is pure Python.

So the HITL **works on Windows**, through the console, and the
`whiptail` method is the one that does not.  The defect is that
`requirements.txt` claims a dependency the Windows machine cannot use.

### 3.6 What is already right

| the thing | where | the state |
|---|---|---|
| the configuration file | `components/config.py:136` | `%APPDATA%\torvalds\config.toml` |
| the state file | `components/state.py:157` | `%LOCALAPPDATA%\torvalds\state.json` |
| the file of the MCP servers | `DEPLOYMENT.md:548` | `%APPDATA%\torvalds\mcp.toml` |
| the log directory | `components/file_logging.py:174` | `~/.torvalds/logs` — `expanduser`, so it is `%USERPROFILE%` on Windows |
| the toolkit gate | `agent_tool_retriever.py:240` | the Windows toolkit loads on `win` only |
| the orchestrator gate | `agent-torvalds.py:708` | `platform.system() == "Windows"` |
| the Windows toolkit | `toolkits/windows-toolkit/` | a module of its own, PowerShell, standard library only |
| the cache lock | `agent_cache_system.py:27` | `import fcntl` is **already guarded** with `except ImportError` — the project has done this before |

The last row is the precedent that matters: the project already knows
how to write a Unix-only import so that Windows survives it.

### 3.7 The gap that is not in the code — PostgreSQL and pgvector

The bash script installs PostgreSQL **with the pgvector extension** when
it is asked for, and `setup_postgres_db.sql` creates the schema.

On Windows there is no `apt`, and **there is no pgvector for Windows
PostgreSQL** in the way there is for Debian.  The extension has to be
built, or the database has to be a container, or the feature has to be
documented as manual.

This is the one part of the deployment that **cannot** be a mirror of
the Linux script, and it is the reason the proposal does not simply say
"port the bash script".

## 4. The shape

### 4.1 The recommendation — a PowerShell script, then a wrapper

The Linux deployment is a **script**, and the Windows deployment should
be a script too.  The wrapper comes second.

| | the shape | why |
|---|---|---|
| **A — a PowerShell script** | `deploy/deploy-torvalds.ps1` | the mirror of what exists; testable; no build step; the operator can read it |
| **B — a frozen executable** | `torvalds.exe` via PyInstaller | **not recommended** — see 4.2 |
| **C — an MSI** | WiX Toolset | a good end, and it needs A first |
| **D — an MSIX** | the Store format | **not recommended** — the sandbox forbids what the agent does |

**A is the recommendation**, and **C is the goal**: the script does the
work, and the MSI wraps the script so that the operator gets a Start Menu
entry, an uninstaller, and a shortcut.

### 4.2 Why not a frozen executable

PyInstaller is the obvious answer to "an installer for a Python program",
and it is the wrong one here, for three reasons that are specific to
this project:

1. **Every toolkit directory has a hyphen.**  **All thirteen** of them
   do — `toolkits/mcp-toolkit/`, `toolkits/windows-toolkit/` and eleven
   others — and not one of them can be imported by name.  The project
   solves it with a `sys.modules` alias
   (`toolkits/__init__.py:326`).  A freezer collects modules by
   **import**, and the alias is published at runtime — the collector
   never sees the real name.
2. **LlamaIndex imports a great deal dynamically.**  The toolkits are
   discovered by name at runtime, and the retriever imports them behind
   guards.  A frozen build that misses one module fails at the moment
   the tool is needed, not at the moment it is packaged.
3. **The agent needs Ollama anyway.**  The models are ~16 GB and they
   live in the Ollama server, not in the executable.  A frozen agent
   that cannot reach a local Ollama is a frozen agent that does not
   work, so the installer has to install Ollama either way — and then
   the frozen part is the smaller half of the problem.

### 4.3 The phases of the script

The bash script has eight phases, and the PowerShell script should have
the same eight, in the same order, with the same options.

| the phase | the bash script | the PowerShell script |
|---|---|---|
| 1. pre-flight | the root check, the log file, the sudo timestamp, the interpreter | the administrator check, the log file, the interpreter |
| 2. system detection | the distribution, the package manager, the architecture | the edition, the architecture, the `py` launcher |
| 3. system packages | `build-essential`, `curl`, `git`, `python3`, `python3-venv`, `python3-pip` | nothing — the wheels carry it |
| 4. PostgreSQL | the server, the database, the user, the schema | **the open question — see section 8** |
| 5. the virtual environment | `.venv`, the pinned dependencies, the self-repair of a half-built environment | the same, with `py -3.12 -m venv` |
| 6. Ollama | the server, the systemd service, the chat model, the embedding model | `OllamaSetup.exe`, the tray app, the two `ollama pull` |
| 7. configuration | the `.env`, the database configuration | the same |
| 8. verification | every step is checked, and the result is reported | the same |

The order is the order of `main()` in `deploy/deploy-torvalds.sh:1289`,
and it is the order the wiki already documents
(`wiki/Deployment.md`, *The eight phases*).  The Windows script should
be learned as the same eight steps, and the two should be taught
together.

The **options** should be the same too, so that the two scripts are
learnable as one:

| the bash option | the PowerShell option |
|---|---|
| `-h, --help` | `-?` / `-Help` |
| `-v, --version` | `-Version` |
| `-n, --non-interactive` | `-NonInteractive` |
| `-s, --skip-ollama` | `-SkipOllama` |
| `-p, --skip-pip` | `-SkipPip` |
| `-w, --with-postgres` | `-WithPostgres` |
| `-m, --model MODEL` | `-Model` |
| `-e, --embedding-model MODEL` | `-EmbeddingModel` |
| `-l, --log-file PATH` | `-LogFile` |
| `-d, --deploy-dir PATH` | `-DeployDir` |
| `-u, --pg-user USER` | `-PgUser` |
| `-P, --pg-password PASS` | `-PgPassword` |
| `-D, --pg-database DB` | `-PgDatabase` |
| `-H, --pg-host HOST` | `-PgHost` |
| `-O, --pg-port PORT` | `-PgPort` |

The **fifteen** options of the bash script, in the order of its usage
block (`deploy/deploy-torvalds.sh:14`).  The last five belong to
PostgreSQL and are only read with `--with-postgres`; they are listed
here so that the two scripts are the same script in two shells.

The **contract** of the bash script is eleven invariants and a drift
proof (`deploy/tests/verify_deploy_layout.py`, and the twelve deliberate
breakages of `verify_harness_catches_regressions.py`).  The PowerShell
script should have the same: the same invariants, the same proof, and
the same rule that `--help` and `--version` are **queries** — stdout,
exit 0 — while everything else goes to stderr.

### 4.4 The code the installer needs

The three defects of section 3.3, 3.4 and 3.5 are small, and they are
the only code the installer needs.  They are listed here as the shape of
the work, not as a change made by this document.

| the defect | the shape of the fix | the size |
|---|---|---|
| `os.sysconf` | a `WindowsProcessReader` behind the seam that `core/proc/reader.py` already has, or a guard that reports the pane as unavailable | the seam exists; the backend is the work |
| `signal.SIGQUIT` | `getattr(signal, "SIGQUIT", None)` and a filter of the `None` | three lines |
| `whiptail` | `shutil.which` instead of `which`, and `whiptail` moved out of the hard requirements into an extra | two lines and a `requirements.txt` |

The `whiptail` change is the one with a **decision** in it, and the
decision is not technical: `requirements.txt` is a single file for every
platform, and the project has no notion of an extra yet.  The
alternatives are a marker (`requirements-win.txt`), an extra in a
`pyproject.toml` that does not exist yet, or a comment in the file that
says the dependency is Linux-only.  The third is the cheapest and the
least honest.

## 5. What it costs

| | the cost | when |
|---|---|---|
| the PowerShell script | the mirror of the bash one — eight phases, fifteen options | once |
| the contract harness | the mirror of `deploy/tests/` — eleven invariants and a drift proof | once |
| the three fixes of 4.4 | the `os.sysconf` backend is the only real work | once |
| the MSI | a WiX project, a Start Menu entry, an uninstaller | once |
| the CI job | a `windows-latest` runner, a second baseline | once |
| the disk | the models are ~16 GB and they are **not** in the installer | the operator's machine |
| the time of the operator | the models are pulled, not shipped | the operator's machine |

The **models are the cost that cannot be engineered away**.  A 16 GB
download is not something an installer should do silently, and the bash
script does it because the operator asked for it with a flag.

## 6. The limits

1. **The TUI needs a backend, not a guard.**  A guard that reports the
   process pane as unavailable is honest and cheap; a `psutil` backend
   is a second implementation of a module that was written to read
   `/proc` on purpose.  The project **declined `psutil` once already**
   (`docs/proposals/process_monitoring.md`, section 8), and the
   decision was deliberate.  The Windows backend is the same question
   again, and it deserves the same answer.
2. **PostgreSQL with pgvector is not a mirror.**  Section 3.7.  It is
   the one phase that cannot be a translation.
3. **The CI baseline is a second baseline.**  `docs/ci.md` records 40
   known failures on `ubuntu-latest`.  A `windows-latest` runner has a
   **different** set — the tests that read `/proc` fail there, and the
   tests that read a Windows path fail here.  The gate compares against
   a committed baseline, so the Windows job needs its own.
4. **The MSI is not the script.**  An MSI that runs a PowerShell script
   is an MSI that runs a PowerShell script, and the script is where the
   behaviour lives.  The MSI is a shell.
5. **The agent is not a Windows service.**  It is an interactive
   console with a TUI, and it talks to a local Ollama.  A service
   installation would need a different product.

## 7. What it does **not** do

* **It does not change the agent.**  The orchestrators, the toolkits and
  the retriever are not rewritten for Windows.  The three fixes of 4.4
  are guards and a backend, not a port.
* **It does not make the agent an MSIX.**  The Store format sandboxes
  the application, and the agent starts programs, writes to the file
  system and reaches a local server.
* **It does not ship the models.**  They are ~16 GB, they belong to
  Ollama, and the operator pulls them.
* **It does not replace the bash script.**  The two coexist, and the
  two are learned as one.
* **It does not touch the wiki or `DEPLOYMENT.md` in this change.**
  Both describe what **exists**.  They are updated when the installer
  exists, and not before — a document that describes an installer that
  is not there is a lie with a version number.

## 8. The questions for the operator

1. **The shape of the installer.**  The recommendation: the **PowerShell
   script first**, and the MSI after it, because the script is the
   behaviour and the MSI is a shell around it.  The alternative — the
   MSI first — puts the work in the wrong order, and the frozen
   executable is not recommended at all (section 4.2).
2. **The process pane on Windows.**  The recommendation: a **guard** that
   reports the pane as unavailable, and no `psutil`.  The project
   declined `psutil` once already, on purpose, and the TUI is a
   convenience — the agent works without the pane.  The alternative is a
   second backend, and it is a real piece of work.
3. **PostgreSQL on Windows.**  The recommendation: **out of scope for
   the first version**, and the database toolkit documented as manual on
   Windows.  The alternative — a container, or a built pgvector — is a
   project of its own, and the agent does not need a database to run.
4. **The branch.**  The work goes on a branch of its own, off `master`,
   and it reaches `master` through a pull request.  The name is part of
   the question, and the branch is created with the approval of the
   operator.

## 9. The branch

**This document** rides the branch it was written on, and it changes
nothing: it is a proposal, and the README and the changelog are not
touched by it.

**The work it proposes** goes on its own branch, off `master`, and it
reaches `master` through a pull request.  The branch is created with the
approval of the operator, and the name is part of that question.
