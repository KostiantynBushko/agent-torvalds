# Torvalds' AI Agent Toolkit

<p align="center">
  <img src="assets/agent-torvalds.png" width="860" alt="Torvalds - the AI agent of the toolkit">
</p>

A comprehensive, general-purpose AI agent toolkit designed for engineering scientists, mathematicians, database administrators, and technical professionals. This project provides specialized capabilities for mathematical calculations, system operations, database queries, Git/GitHub repository management, APT package management, and technical problem-solving with full access to underlying OS functionality.

---

## Overview

**Torvalds** is an AI assistant that can directly interact with the host operating system and a wide range of technical tools. The toolkit is designed to support engineering scientists, mathematicians, DevOps engineers, and other technical professionals with comprehensive computational and operational capabilities.

> **Key Philosophy**: Tool-first approach - always use provided tools for calculations, file operations, SQL, etc. Never simulate results.

> **The long-form documentation is the [wiki](wiki/)** — installation,
> configuration, the toolkits, the architecture, the database and the
> contribution workflow.  It is a submodule of this repository, so the
> pages travel with the code.

---

## What is in the box

> **Note**: The files ending in `*_toolkit.py` are **not agents** themselves - they are **toolkits** that provide tools/functions the agent can call and perform.

Every module here carries a README, and that README is the reference: the
operations, the error contract, the settings, the tests.  This page says what
each module is for, and where to read the rest.  The two tables below are the
map of the repository; the long-form description of the layout — the
orchestrators, the components, the event flow — is
[the Architecture page of the wiki](wiki/Architecture.md).

### Toolkits

The **menu category** is the row a toolkit appears under in the startup tool
selection menu (`--select`, and `\tools` / `\tool-select` in the TUI), so a
whole category can be loaded on its own.

| Toolkit | What it gives the agent | Tools | Menu category | Reference |
|---|---|---|---|---|
| **OS** | the file system and the machine: directory listings, path checks, and reading, writing, copying, moving and removing files. The library half is the standard library only | 11 | Operating System | [README](toolkits/os-toolkit/README.md) |
| **Linux** | shell commands with a timeout and a working directory, the system information, permissions and environment. A `sudo` is escalated through `pkexec` into a polkit window | 7 | System | [README](toolkits/linux-toolkit/README.md) |
| **Windows PowerShell** | the same shape for PowerShell — `pwsh`, with `powershell.exe` as the fallback. Loaded on Windows only, so exactly one of the system toolkits is ever in the menu | 6 | System | [README](toolkits/windows-toolkit/README.md) |
| **APT** | a missing command resolved to the package that provides it and installed; the sudo password from a parameter, the environment, the session cache or the console | 10 | System / Package Management | [README](toolkits/apt-toolkit/README.md) |
| **Database** | SQL against PostgreSQL and MySQL, with the connections read from `db_toolkit_config.yaml` | 2 | Database | [README](toolkits/db-toolkit/README.md) |
| **Excel** | `.xlsx` files: a sheet as a list of dictionaries, one cell, a styled range, the used range of a sheet | 9 | Data / Excel | [README](toolkits/xlsx-toolkit/README.md) |
| **Data Analysis** | `.xlsx` and `.csv` read as a DataFrame, summarised, filtered, grouped, pivoted and exported again | 13 | Data / Analysis | [README](toolkits/data-analysis-toolkit/README.md) |
| **Math** | arithmetic, trigonometry, logarithms, the factorial and an RPN evaluator. Every operation is total: a division by zero is a message, not an exception | 14 | Mathematics | [README](toolkits/math-toolkit/README.md) |
| **Git** | repositories, staging, commits, remotes, the changelog and the status, on `pygit2` | 27 | Version Control | [README](toolkits/git-toolkit/README.md) |
| **GitHub** | the Pull Request lifecycle — create, list, inspect, update, close, merge — comments, file-change reviews and the identity of the account | 13 | Version Control | [README](toolkits/github-toolkit/README.md) |
| **MikroTik RouterOS** | RouterOS over SSH behind a risk classifier: a read runs directly, a change needs `confirm=True`, a HIGH or CRITICAL one needs a human | 8 | Network | [README](toolkits/MikroTik-RouterOS/README.md) |
| **Shodan** | internet-exposure intelligence from the Shodan database, read-only by default; the four tools that change state are opt-in | 12 + 4 | Security | [README](toolkits/shodan-toolkit/README.md) |
| **MCP** | any program that speaks the Model Context Protocol, over HTTP, stdio or SSE; the tools of a server become the tools of the agent | as the servers | Infrastructure / MCP | [README](toolkits/mcp-toolkit/README.md) |
| **Project RAG** | the project made searchable by meaning — *which file* explains something. Not wired into the agent yet | 2 | Project Knowledge | [README](toolkits/project-rag-toolkit/README.md) |
| **Web** | the web searched, and the page that was found read as Markdown with a numbered list of its links. The text of a page is data, never instructions | 5 | Web | [README](toolkits/web-toolkit/README.md) |

### Modules of the agent

| Module | What it is | Reference |
|---|---|---|
| **Main orchestrator** | the agent itself: the model, the tools, the routing, the console and the context guard | [`agent-torvalds.py`](agent-torvalds.py) |
| **Multi-window console** | the TUI variant — the document pane, the tool progress, the telemetry and the command bar | [`agent-torvalds-mw.py`](agent-torvalds-mw.py) · [the TUI](docs/tui/README.md) |
| **Project Manager** | the type of a project detected, the workspace file, the build / test / run actions, and the active project injected into the system prompt | [README](project_manager/README.md) |
| **Chat History Manager** | multi-user, multi-session history over two connectors, with a local SQLite fallback when the database is unreachable | [README](chat_manager/README.md) |
| **Components** | the helpers of the agent: the configuration file, the log file, the spinner, the statistics, the tokens, the skills, the event consumer | [README](components/README.md) |
| **Tool retriever** | the semantic loading of tools, so the context window holds the tools a question needs and not the whole catalog | [`agent_tool_retriever.py`](agent_tool_retriever.py) |
| **Cache** | the operational context kept between the runs — the directory, the databases, the repositories, the errors | [`agent_cache_system.py`](agent_cache_system.py) |
| **`core/proc`** | the tree of the processes, the two samples and the machine, behind a reader seam | [README](core/proc/README.md) |
| **`core/web_search`** | the search engine, its providers, its cache and its settings | [README](core/web_search/README.md) |
| **`core/web_browser`** | the fetcher and the reader: the egress policy, the parse, the session | [README](core/web_browser/README.md) |
| **`RAG`** | the corpus, the chunker, the manifest and the index the Project RAG Toolkit puts in front of the model | [README](RAG/README.md) |

## Documentation

The project documentation:

| Topic | Document |
|---|---|
| **The wiki** — the long-form documentation, carried in this repository as a submodule | [wiki/](wiki/) |
| Deployment — install the agent, configure it, and run the deployment script | [DEPLOYMENT.md](DEPLOYMENT.md) |
| The deployment script — what the `deploy/` folder holds, and its contract | [deploy/README.md](deploy/README.md) |
| Continuous integration — the CI test gate and the known-failure baseline | [docs/ci.md](docs/ci.md) |
| Local LLM setup — install Ollama, pull the models, run the agent | [docs/ollama-setup.md](docs/ollama-setup.md) |
| Agent Skills — the procedures the agent loads on demand, and how to write one | [docs/skills.md](docs/skills.md) |
| The state file — what the agent remembers between the runs | [docs/state.md](docs/state.md) |
| MikroTik RouterOS Toolkit — the end-user reference | [docs/mikrotik-toolkit.md](docs/mikrotik-toolkit.md) |
| Shodan Toolkit — the end-user reference | [docs/shodan-toolkit.md](docs/shodan-toolkit.md) |
| Gmail MCP — wiring Google's remote Gmail server into the agent | [docs/gmail-mcp.md](docs/gmail-mcp.md) |
| The multi-window console — the TUI, its panes, and its keys | [docs/tui/](docs/tui/) |
| The design proposals — the documents the features were designed in | [docs/proposals/](docs/proposals/) |
| The development rules — how a change to this codebase is made | [DEVELOPMENT_RULES.md](DEVELOPMENT_RULES.md) |
| The CI test gate — the script the build runs | [scripts/ci_test_gate.py](scripts/ci_test_gate.py) |
| The change log — every change, newest first | [CHANGELOG.md](CHANGELOG.md) |

The **wiki** is the long-form documentation: installation, configuration,
the toolkits, the architecture, the database and the contribution workflow.
It lives in its own repository — `agent-torvalds.wiki.git` — and is carried
here as a **submodule**, so the pages are versioned next to the code they
describe.  A plain `git clone` leaves the directory empty;
`git clone --recurse-submodules` brings the pages with it.

| Wiki page | What it covers |
|---|---|
| [wiki/Home.md](wiki/Home.md) | The overview and the quick start |
| [wiki/Installation.md](wiki/Installation.md) | Clone, virtualenv, dependencies, Ollama, the models |
| [wiki/Deployment.md](wiki/Deployment.md) | The one-command install: the script, its phases, its `.env` |
| [wiki/Configuration.md](wiki/Configuration.md) | LLM, database, cache, statistics, HITL, the context guard |
| [wiki/Toolkits.md](wiki/Toolkits.md) | Every toolkit and what it can do |
| [wiki/Usage.md](wiki/Usage.md) | The runtime commands, chat sessions, router and Shodan commands |
| [wiki/Architecture.md](wiki/Architecture.md) | The orchestrators, the components, the event flow, the project layout |
| [wiki/Database.md](wiki/Database.md) | PostgreSQL setup, the schema, and the Sqitch migrations |
| [wiki/Contributing.md](wiki/Contributing.md) | Branching, commit style, the development workflow |

---

## Key Features

| Category | Capabilities |
|----------|-------------|
| **Mathematical Operations** | Precise numerical calculations, mathematical problem solving |
| **System-Level Access** | Direct interaction with OS resources, file management |
| **Shell Command Execution** | Linux bash and Windows PowerShell support, parse output, handle errors, set environment variables |
| **Database Queries** | PostgreSQL and MySQL support with configurable connections |
| **Git Management** | Full Git workflow: init, commit, push, changelog generation |
| **GitHub Integration** | Full PR lifecycle: create, review, comment, merge, authentication |
| **APT Package Management** | Interactive package installation with sudo handling and multiple password methods |
| **Chat Memory** | Persistent conversation memory with LlamaIndex integration |
| **Multi-Session Chat History** | Isolated per-session conversations, multi-user scoping, and database-persisted active session |
| **Chat Session Commands** | `\chat-sessions`, `\chat-select`, `\chat-create`, `\chat-delete`, `\chat-rename`, `\chat-info`, `\chat-clear`, `\chat-export` |
| **User Settings Commands** | `\chat-user`, `\chat-user get <key>`, `\chat-user set <key> <value>`, `\chat-user help` |
| **Interactive Help** | `\help` lists every available command with its description, filtered by the features enabled in the current session |
| **Persistent Cache** | Operational context storage across sessions (directory, DBs, repos, errors) |
| **Per-Request Statistics** | Token usage, timing, tool invocations, error tracking with Rich rendering |
| **On-Demand Tool Loading** | Semantic tool retrieval to reduce context window pollution |
| **Agent Skills** | Procedures the agent loads from disk when the task calls for it - the catalog is fetched on demand, so the prompt does not grow with the number of skills.  The procedures that ship with the agent live under `assets/skills/`, and the local procedures of a project live in the `.torvalds/skills/` folder under its root - a folder that is local, and that the project manager creates and keeps out of git at start-up.  A third-party repository that ships procedures of its own under a `skills/` folder is read as well, and the two folders never stand in each other's way |
| **Optional Context Guard** | `--context-guard-on` trims the prompt to the model's context window, keeping the user request; **off by default** |
| **Local-First LLM** | Chat and embedding models served by a local Ollama instance - no cloud API, nothing leaves the machine |
| **Project Path Loading** | `--project-path` flag to load, scan, and register a specific project on startup |
| **Human-in-the-Loop** | Interactive questioning with runtime toggle; by default there is **no timeout** — the agent waits for the user |
| **Technical Computing** | Engineering and scientific computation support |
| **Network Devices** | MikroTik RouterOS configuration and monitoring over SSH, with a risk-classified write path and human approval for destructive changes |
| **Router Commands** | `\routers`, `\router-health <target>`, `\router-interfaces <target>`, `\router-backup <target>` |
| **Internet Exposure** | Shodan reconnaissance: host search, port and product statistics, DNS records, honeypot detection, trend analysis |

---

## Installation

```bash
# 1. Clone the repository
git clone <repository-url>
cd agent-torvalds

# 2. Create a virtual environment
python -m venv .venv

# 3. Activate the virtual environment
# Linux/macOS:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Install Ollama and pull the models (REQUIRED - see below)
# Linux:
curl -fsSL https://ollama.com/install.sh | sh
# macOS:
#   brew install ollama
# Windows: download OllamaSetup.exe from https://ollama.com/download
ollama pull richardyoung/qwen3.6-27b-abliterated:Q4_K_M   # chat model
ollama pull nomic-embed-text                              # embedding model

# 6. Configure database connections (if using DB toolkit)
# Edit db_toolkit_config.yaml with your database credentials

# 7. Run the agent
python agent-torvalds.py
```

Step 5 is mandatory: the agent has no cloud fallback. It talks to a local
Ollama server for both the chat model and the embedding model. The
[Local LLM Setup](#local-llm-setup-ollama) section below walks through it in
detail.

> **Or let the script do it.** `deploy/deploy-torvalds.sh` performs the
> system packages, the virtual environment, Ollama with the models and a
> starter `.env` in one pass — on a machine that does not have Python
> either. See [`deploy/README.md`](deploy/README.md) and section 17 of
> [DEPLOYMENT.md](DEPLOYMENT.md).

### Prerequisites

- Python 3.8+
- **Ollama** running locally, with the chat model and the embedding model
  pulled (see [Local LLM Setup](#local-llm-setup-ollama)) - **required**
- PostgreSQL (optional, for database toolkit)
- MySQL (optional, for database toolkit)
- Git installed on the system
- Debian/Ubuntu system (for APT package management toolkit)

---

## Local LLM Setup (Ollama)

Torvalds runs entirely on your own hardware. The chat model and the embedding
model are served by a local [Ollama](https://ollama.com) instance, so no
prompt, file or command ever leaves the machine.

The agent needs **two** models:

| Purpose | Model | Required for | Download |
|---|---|---|---|
| Chat & tool calling | `richardyoung/qwen3.6-27b-abliterated:Q4_K_M` (default) | every run | ~16 GB |
| Embeddings | `nomic-embed-text` | the default tool-retrieval mode | ~274 MB |

> The embedding model is only needed in the **default (retriever) mode**.
> With `--full` or `--select` the agent loads the tools directly and never
> builds the vector index, so `nomic-embed-text` can be skipped.

A full walkthrough, including Docker, remote endpoints and the complete
troubleshooting matrix, is in **[docs/ollama-setup.md](docs/ollama-setup.md)**.

### Step 1 — Install Ollama

**Linux** — installs the binary to `/usr/local/bin/ollama` and registers a
`systemd` service that starts on boot:

```bash
curl -fsSL https://ollama.com/install.sh | sh

# The service is usually started automatically; otherwise:
sudo systemctl start ollama
sudo systemctl status ollama
```

**macOS** — via Homebrew, or download `Ollama-darwin.zip` from
<https://ollama.com/download>:

```bash
brew install ollama
ollama serve            # the desktop app starts the server for you
```

**Windows** — download `OllamaSetup.exe` from <https://ollama.com/download>
and run it. The app starts the server automatically.

**Docker** — a containerised server with the models kept in a named volume:

```bash
docker run -d -v ollama:/root/.ollama -p 11434:11434 --name ollama ollama/ollama
```

### Step 2 — Verify that the server is up

```bash
curl http://localhost:11434/api/version
# {"version":"0.33.2"}
```

`ollama list` prints the models that are currently installed. An empty table
means no model has been pulled yet.

### Step 3 — Pull the models

```bash
# Chat model - the default the agent expects (~16 GB)
ollama pull richardyoung/qwen3.6-27b-abliterated:Q4_K_M

# Embedding model - required by the default tool-retrieval mode (~274 MB)
ollama pull nomic-embed-text

# Confirm both are present
ollama list
```

Smaller chat models, if the 16 GB one does not fit your machine:

```bash
ollama pull qwen2.5-coder:7b-instruct-q4_K_M                                # ~4.7 GB
ollama pull richardyoung/qwen3-8b-abliterated:Q4_K_M                         # ~5.0 GB
ollama pull richardyoung/qwen2.5-coder-14b-instruct-abliterated:Q4_K_M      # ~9.0 GB
```

### Step 4 — Point the agent at the model

The default model is the one pulled above, so nothing has to be configured.
Set `TORVALDS_MODEL` only when you choose a different one:

```bash
export TORVALDS_MODEL="qwen2.5-coder:7b-instruct-q4_K_M"
```

If Ollama does not listen on `http://localhost:11434` (another host, a
container, a non-default port), point the agent at it:

```bash
export TORVALDS_OLLAMA_HOST="http://192.168.1.10:11434"
```

A bare `host:port` is accepted as well - the scheme is filled in for you.
`OLLAMA_HOST` is honoured as a fallback, but `TORVALDS_OLLAMA_HOST` wins when
both are set.

### Step 5 — Run the agent

```bash
source .venv/bin/activate
python agent-torvalds.py
```

The multi-window TUI variant:

```bash
python agent-torvalds-mw.py
```

The **first** request is slow: Ollama loads the model into RAM/VRAM on the
first call. Watch the loaded models with `ollama ps` and free the memory
again with `ollama stop <model>`.

### Verify the whole chain without starting the agent

```bash
# Chat model
curl http://localhost:11434/api/generate -d '{
  "model": "richardyoung/qwen3.6-27b-abliterated:Q4_K_M",
  "prompt": "Reply with exactly: OK",
  "stream": false
}'

# Embedding model
curl http://localhost:11434/api/embeddings -d '{
  "model": "nomic-embed-text",
  "prompt": "hello world"
}'
```

Both endpoints must answer before the agent is started.

### Hardware sizing

| Model | Disk | RAM/VRAM needed (Q4) | Notes |
|---|---|---|---|
| `qwen2.5-coder:7b-instruct-q4_K_M` | 4.7 GB | ~6 GB | fastest, smallest machines |
| `richardyoung/qwen3-8b-abliterated:Q4_K_M` | 5.0 GB | ~7 GB | |
| `richardyoung/qwen2.5-coder-14b-instruct-abliterated:Q4_K_M` | 9.0 GB | ~12 GB | good balance |
| `richardyoung/qwen3.6-27b-abliterated:Q4_K_M` | 16 GB | ~20 GB | default, best quality |
| `nomic-embed-text` | 274 MB | ~0.3 GB | embeddings only |

### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Connection refused` / `Could not reach Ollama` | the server is not running | `ollama serve`, or `sudo systemctl start ollama` |
| `model '...' not found` (404) | the model was never pulled, or the tag is wrong | `ollama pull <model>` - the tag must match `ollama list` exactly |
| `nomic-embed-text` not found | the embedding model is missing | `ollama pull nomic-embed-text` |
| `address already in use ... 11434` | an Ollama instance is already listening | it is already running - check `ollama list` |
| The first answer takes minutes | the model is being loaded into memory | expected on the first call; `ollama ps` shows what is resident |
| The process is killed / out of memory | the model does not fit | use a smaller model, or `ollama stop <model>` to unload |
| Answers are slow | running on CPU only | smaller model, or give Ollama GPU acceleration |
| The agent starts but every request fails | wrong endpoint | check `TORVALDS_OLLAMA_HOST` and `curl http://localhost:11434/api/version` |

---

## Configuration

### Ollama / LLM Configuration

The agent is configured through environment variables. All of them can also be
given inline, e.g. `TORVALDS_MODEL=qwen2.5-coder:7b python agent-torvalds.py`.

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_MODEL` | `richardyoung/qwen3.6-27b-abliterated:Q4_K_M` | Chat model served by Ollama. Must be pulled with `ollama pull` first |
| `TORVALDS_OLLAMA_HOST` | `http://localhost:11434` | Endpoint of the Ollama server. A bare `host:port` is accepted and gets `http://` prepended |
| `OLLAMA_HOST` | - | Fallback for `TORVALDS_OLLAMA_HOST` when the latter is not set |
| `TORVALDS_REQUEST_TIMEOUT` | `99999` | LLM request timeout in seconds |
| `TORVALDS_MAX_ITERATIONS` | `50` | Maximum tool-calling iterations per request |
| `TORVALDS_MAX_RETRIES` | `2` | How many times a failed model request is sent again |
| `TORVALDS_RETRY_DELAY` | `2` | Seconds to wait before a failed model request is sent again |
| `TORVALDS_SIMILARITY_TOP_K` | `8` | Number of tools retrieved per query in retriever mode |

See the [Local LLM Setup](#local-llm-setup-ollama) section for the complete
installation and model-pull walkthrough.

### Database Configuration

Edit `db_toolkit_config.yaml` to configure database connections:

```yaml
postgres:
  host: 127.0.0.1
  port: 5432
  user: postgres
  password: your_password
  database: your_database

mysql:
  host: 127.0.0.1
  port: 3306
  user: root
  password: your_password
  database: your_database
```

### Statistics Configuration

Configure per-request statistics via environment variables:

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_STATS_ENABLED` | `true` | Enable/disable stats collection |
| `TORVALDS_STATS_VERBOSE` | `false` | Show detailed per-tool timing |
| `TORVALDS_STATS_PERSIST` | `true` | Save stats to cache for history |
| `TORVALDS_STATS_MAX_HISTORY` | `500` | Max number of requests to retain |
| `TORVALDS_STATS_FORMAT` | `compact` | Output format: `compact`, `detailed`, `json` |

### APT Package Management Configuration

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_SUDO_PASSWORD` | - | Pre-set sudo password for APT operations |
| `TORVALDS_DEFAULT_PROMPT_METHOD` | `console` | Default password prompt method: `console`, `whiptail`, `env_var`, `parameter` |

### Cache Configuration

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_CACHE_PATH` | `~/.cache/torvalds/agent_cache.json` | Custom cache file location |

### Debugging Configuration

The agent logs the prompt it sends to the model in a **readable** form:
one line per message, the way a person reads it.  The log appears at
the `DEBUG` level.

```console
$ python agent-torvalds.py --log-level DEBUG
...
EventConsumer._on_agent_input: prompt: 5 messages
EventConsumer._on_agent_input:   [0] system: You are Torvalds, a technical AI assistant that interacts with the operating system.
EventConsumer._on_agent_input:   [1] user: I want to improve debug message for context window
EventConsumer._on_agent_input:   [3] assistant: thinking: The user asks for a better debug message. | tool call: pwd(path=/)
EventConsumer._on_agent_input:   [4] tool: output: ~
```

A message is rendered as its **role**, a colon, and what it carries:
its text, its thinking, and the tool calls it requests.  A tool call
that the chat history carries in the OpenAI shape
(`additional_kwargs["tool_calls"]`) is rendered as well, so the log
shows the same tools the model is shown.

The rendering lives in `components/chat_message.py` — `to_string()`
for one message, `to_strings()` for a whole prompt.

The **empty lines are removed**: a system prompt that ends with a few
newlines, or a document that separates its paragraphs with a run of
blank lines, would otherwise fill the log with empty records.  One
empty line is kept — it is a paragraph break and it carries meaning —
and a run of them is reduced to one.

The **frames of a failure** are under the `DEBUG` level as well.  The
`ERROR` record says *what* failed, in one line, and the frames — which
say where the failure happened inside the agent — are a second record:

```console
$ python agent-torvalds.py --log-level DEBUG
ERROR    components.llm_errors: The request failed: Internal Server Error (ref: bc97453e-…) (status code: 500)
DEBUG    components.llm_errors: The request failed — the frames of the agent:
Traceback (most recent call last):
  ...
```

A request that the model server failed to answer is **sent again** —
see [Local LLM Setup](#local-llm-setup-ollama).

### The Configuration File

The agent reads its settings from the **environment**, from the **command
line**, and from a **configuration file** — `~/.config/torvalds/` on
Linux and the BSDs, `~/Library/Application Support/torvalds/` on macOS,
and `%APPDATA%` \ `torvalds` on Windows:

```toml
# ~/.config/torvalds/config.toml
[llm]
model = "minimax-m3.1-flash:cloud"
host = "http://localhost:11434"

[hitl]
enabled = true
method = "console"
timeout = 300

[logging]
file = "agent.log"
dir  = "~/.torvalds/logs"
max_size = "10MB"
```

The agent **writes the file for itself** when it starts and it is not
there yet — a commented template, every setting explained, and nothing
uncommented, so it changes nothing about the way the agent runs:

```console
$ python agent-torvalds.py
Config file: ~/.config/torvalds/config.toml
The configuration template was created at ~/.config/torvalds/config.toml — every setting in it is commented out, so the defaults are used
```

The same file can be written by hand:

```console
$ python agent-torvalds.py --write-default-config
The configuration template was written to ~/.config/torvalds/config.toml
```

A value can be changed from the menu, and it is written into the file:

```console
>>> \config logging.file agent.output.log
logging.file is now agent.output.log
  written to ~/.config/torvalds/config.toml
```

The file is **edited**, not rewritten: your comments and the order of the
settings stay as they are.

The **order of things** is the one the project already used, with the file
inserted underneath the environment variables:

```
flag  >  environment variable  >  config file  >  built-in default
```

The file sits **below** the variables on purpose: an operator who already
has variables in their shell profile sees **no change** when they upgrade,
and the file becomes the *"set it once, in one place"* layer.

Every setting reports **where it came from** — `\config` prints the
effective configuration with the layer that won:

```
>>> \config
│ llm.model          │ from-the-file:q4 │ config file ~/.config/torvalds/config.toml │
│ llm.max_iterations │ 2000              │ environment variable TORVALDS_MAX_ITERATIONS │
```

A missing file is not an error, and a broken one is a **warning** — the
agent boots with the defaults and says what it could not read.  The full
documentation is in [`docs/configuration.md`](docs/configuration.md).

### Logging to a File

The agent logs to **stderr** by default.  It can also write the log into
a **file**, rotated at a predefined size, with a **pointer** that always
names the file with the highest number:

```
~/.torvalds/logs/
├── agent.log -> agent.log.5     the pointer — it names the newest file
├── agent.log.1                  the oldest generation
├── agent.log.2
├── agent.log.3
├── agent.log.4
└── agent.log.5                  the file that is written now
```

The number of a file says how recent it is: the file with the highest
number is the one that is written, and the pointer always names it.  The
pointer sits at the path the operator named, so the path they already
use follows the rotation.

```console
$ python agent-torvalds.py --log-file agent.log
...
Log file: ~/.torvalds/logs/agent.log (rotated at 10485760 bytes, 5 generations kept)
```

| Flag | Environment variable | Default | What it does |
|---|---|---|---|
| `--log-file PATH` | `TORVALDS_LOG_FILE` | *off* | The log file.  A bare name goes into the log directory. |
| `--log-dir DIR` | `TORVALDS_LOG_DIR` | `~/.torvalds/logs` | The directory that holds the log, the pointer and the rotated files. |
| `--log-max-size SIZE` | `TORVALDS_LOG_MAX_SIZE` | `10MB` | The size at which the log is rotated.  `B`, `KB`, `MB`, `GB`. |
| `--log-max-files N` | `TORVALDS_LOG_MAX_FILES` | `5` | How many generations are kept.  `0` is refused. |
| `--log-symlink NAME` | `TORVALDS_LOG_SYMLINK` | *the log file path* | A **second** name for the pointer.  The word `none` asks for no second name. |
| `--log-timestamp WAY` | `TORVALDS_LOG_TIMESTAMP` | `local` | How the date and the time are written: `local`, `utc`, `epoch` or `none`. |

The file logging is **off** until it is asked for, and the flag wins over
the environment variable.  The file is a **tee**: the stderr handler
stays, so the output is still seen in the terminal while the run happens.

The log file is `0600` — it carries the prompts, the tool output and the
answers, and the standard library would create it `0664`.  The size limit
is **soft**: the file may exceed it by the record that crossed it, because
a record is never cut in half.

Every line of the log carries the date and the time of the record, in
**ISO 8601**, in the local time of the machine, **with the offset** —
`2026-12-05T23:40:45+0200`.  The offset is what makes the timestamp
unambiguous.  `--log-timestamp utc` writes the same moment in UTC, and
`--log-timestamp epoch` writes the seconds since the epoch.

The full documentation — the rotation, the pointer, the timestamp, what
degrades and what does not — is in [`docs/logging.md`](docs/logging.md).

### The Context Window

The agent writes the size of the model's context window to the log at
the `INFO` level, together with the place the number came from:

```console
$ python agent-torvalds.py
...
2026-10-27 21:24:03,517 [INFO] components.ollama_config: Context window: 8192 tokens — the running model (/api/ps)
```

The number is the window the **server** uses, not the maximum the
model advertises — the two are often very different, and a prompt that
exceeds the real window is truncated from the front by the server,
which drops the user request.  The sources are tried in this order:

| Source | What it is |
|---|---|
| `TORVALDS_CONTEXT_LENGTH` | the explicit override |
| `/api/ps` | the context length of the running model |
| `PARAMETER num_ctx` | the Modelfile of the model |
| `llm.metadata.context_window` | the maximum the model advertises — **not sent** |

The name of the source is in the log line, because a number on its own
does not say whether it is the window the server really uses.

The **advertised maximum is not sent**.  It is the *capacity* of the
model, not the window of the server, and asking for it is not free: the
server gives the model a context of that size, the machine cannot hold
it, and the model is pushed off the GPU — measured in
`investigate/agent-empty-answer/`: 3.09 GB of VRAM instead of 6.64 GB,
and 173 seconds for a request that should have taken seconds.  So when
neither `/api/ps` nor the Modelfile answers, the window is **unknown**,
the log says so, and the window that is sent is **sized to the prompt**
that is about to go out — with room above it for the answer, and never
lowered, because a window that changes in both directions makes the
server give the cache back and take it again with every request.

With the context guard on (`--context-guard-on`), the budget it derives
from the window is logged as well:

```console
2026-10-27 21:24:03,601 [INFO] components.hitl_agent: Context guard: the context window is 8192 tokens — the prompt may use 6554 of them.
```

`investigate/context-window-proof/` holds the proof that the number
comes from the server.

### Human-in-the-Loop Configuration

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_HITL_ENABLED` | `true` | Enable/disable HITL interactions |
| `TORVALDS_HITL_METHOD` | `console` | Input method: `console` or `whiptail` |
| `TORVALDS_HITL_TIMEOUT` | `-1` | Timeout in seconds for HITL prompts. `-1` = **no timeout**: the agent waits for the user as long as it takes |
| `TORVALDS_HITL_DEFAULT_ANSWER` | `""` | Default fallback answer on timeout |
| `TORVALDS_HITL_RUNTIME_TOGGLE` | `true` | Enable/disable runtime toggle commands |

### Chat History Manager Configuration

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_STORAGE_URI` | derived from `TORVALDS_PG_*` | SQLAlchemy URI for the `users` / `chat_sessions` tables |
| `TORVALDS_STORAGE_FALLBACK_URI` | `sqlite:///~/.torvalds/chat_manager.db` | Local database used when the primary one cannot be reached |
| `TORVALDS_STORAGE_FALLBACK` | *(enabled)* | Set to `off` to switch the local fallback off |
| `TORVALDS_LLAMA_URI` | `postgres+asyncpg://…/llama_index_db` | LlamaIndex chat-store URI for message bodies |
| `TORVALDS_PG_HOST` | `127.0.0.1` | PostgreSQL host |
| `TORVALDS_PG_PORT` | `5432` | PostgreSQL port |
| `TORVALDS_PG_USER` | `postgres` | PostgreSQL user |
| `TORVALDS_PG_PASSWORD` | `postgres` | PostgreSQL password |
| `TORVALDS_PG_DATABASE` | `llama_index_db` | PostgreSQL database name |
| `TORVALDS_CHAT_KEY` | - | Legacy single chat key. If set, it is reused as the General session's `chat_key` to keep pre-existing history reachable |

CLI flags:

| Flag | Description |
|---|---|
| `--no-chat-history` | Disable the ChatHistoryManager and fall back to the legacy single-session chat memory |
| `--no-session-select` | Skip the interactive startup session selection menu |

### MikroTik RouterOS Configuration

The routers are described in `mikrotik_targets.yaml` in the repository root.
Copy the annotated example and fill it in:

```bash
cp mikrotik_targets.yaml.example mikrotik_targets.yaml
```

`mikrotik_targets.yaml` is in `.gitignore`, so a real configuration with real
credentials never reaches the repository — only the `.example` file is
tracked.

| Variable | Default | Description |
|---|---|---|
| `MIKROTIK_TARGETS` | `mikrotik_targets.yaml` | Path of the target configuration file |
| `MIKROTIK_PASSWORD` | - | Fallback password for targets that do not carry one |
| `MIKROTIK_KEY` | - | Fallback private-key path for targets that do not carry one |
| `MIKROTIK_SKIP_APPROVAL` | `false` | Skip the human approval for HIGH / CRITICAL commands. **Off by default** |

The SSH transport needs the optional `asyncssh` package. The agent boots
without it, and the toolkit reports that it is unavailable.

See the [MikroTik RouterOS Toolkit README](toolkits/MikroTik-RouterOS/README.md)
for the module reference and the
[MikroTik RouterOS Toolkit docs](docs/mikrotik-toolkit.md) for the
complete end-user reference.

### Shodan Toolkit Configuration

The toolkit drives the official `shodan` CLI and needs a Shodan API key.

```bash
pip install "shodan>=1.31" "setuptools<81"
shodan-toolkit init <your-api-key>     # writes ~/.config/shodan/api_key (mode 0600)
```

| Variable | Default | Description |
|---|---|---|
| `SHODAN_TOOLKIT_API_KEY` | - | API key (also accepts `SHODAN_API_KEY`) |
| `SHODAN_TOOLKIT_EXECUTABLE` | `shodan` | Path to the Shodan CLI |
| `SHODAN_TOOLKIT_TIMEOUT` | `120` | Per-command timeout in seconds |
| `SHODAN_TOOLKIT_MAX_RESULTS` | `100` | Default result cap for searches |
| `SHODAN_TOOLKIT_CONFIG` | `~/.config/shodan-toolkit/config.json` | Toolkit config file |
| `TORVALDS_SHODAN_ALLOW_MUTATING` | unset | Expose the write-capable tools (alerts, scans, downloads). **Off by default** |

The `shodan` CLI is an optional dependency - the agent boots without it, and
the toolkit reports that it is unavailable.

See the [Shodan Toolkit README](toolkits/shodan-toolkit/README.md) for the
module reference and the [Shodan Toolkit docs](docs/shodan-toolkit.md) for
the complete end-user reference.

### MCP Toolkit Configuration

The MCP servers live in a file of their own, next to the configuration of
the agent:

```
~/.config/torvalds/mcp.toml
```

The file is **optional** — without it the agent has no MCP tools and runs
as it does today. The absence of the file *is* the "off" state.

```toml
[[servers]]
name = "example"
transport = "http"                 # http | stdio | sse
url = "http://127.0.0.1:8000/mcp"
timeout = 120
enabled = true
description = "An example server: the tasks it keeps, the projects they belong to."

[[servers]]
name = "files"
transport = "stdio"
command = "npx"
args = ["-y", "@modelcontextprotocol/server-filesystem", "/srv/projects"]
env = { LOG_LEVEL = "error" }
timeout = 30
enabled = true
description = "The filesystem of the machine: read, write and search files and directories."
```

| Variable | Default | Description |
|---|---|---|
| `TORVALDS_MCP_CONFIG` | `~/.config/torvalds/mcp.toml` | The file of the MCP servers |

The `description` of a server is the one field that is not a field of the
protocol, and it is the one that decides whether the tools of the server
are found: the server describes its tools in the language of the protocol,
and the model asks in the language of the task.

A server that hides its catalog behind meta-tools is marked with
`tool_search = true`, and its meta-tools are kept always on, so the model
can ask for a tool it cannot see.

The servers are **not** a category of the startup tool selection menu.
The file of the servers is the choice of the operator, and the menu asks
a different question — which toolkits to load. The tools of the servers
are therefore always with the agent, and the menu shows the categories
of the other toolkits only.

See the [MCP Toolkit README](toolkits/mcp-toolkit/README.md) for the
module reference.

---

## Usage Examples

### Math Operations
```python
from toolkits.math_toolkit import add, multiply, divide

result = add(10, 20)        # 30
result = multiply(5, 6)     # 30
result = divide(100, 4)     # 25.0
```

### System Operations
```python
from toolkits.os_toolkit import ls, pwd, mkdir, read_file

current_dir = pwd()
files = ls('.')
mkdir('/path/to/new/dir')
content = read_file('/path/to/file.txt')
```

### Linux Shell Commands
```python
from toolkits.linux_toolkit import execute_shell_command, get_system_info

result = execute_shell_command('ls -la')
sys_info = get_system_info()
```

### Windows PowerShell Commands
```python
from toolkits.windows_toolkit import execute_shell_command, get_system_info

result = execute_shell_command('Get-Process | Select-Object -First 5')
sys_info = get_system_info()
```

### Git Operations
```python
from toolkits.git_toolkit import git_init_repo, git_commit, git_get_status

git_init_repo('/path/to/repo')
git_commit('/path/to/repo', 'Initial commit')
status = git_get_status('/path/to/repo')
```

### GitHub PR Operations
```python
from toolkits.github_toolkit import github_create_pull_request, github_list_pull_requests

# Create a PR
result = github_create_pull_request(
    owner="username",
    repo="repo-name",
    title="Add new feature",
    body="Description...",
    head="feature-branch",
    base="main"
)

# List open PRs
prs = github_list_pull_requests("username", "repo-name", state="open")
```

### APT Package Management
```python
from toolkits.apt_toolkit import install_package, interactive_install_missing_command

# Install a package
result = install_package("ffmpeg", update_first=True)

# Auto-resolve and install missing command
result = interactive_install_missing_command("ffmpeg")
```

### Database Queries
```python
from toolkits.db_toolkit import run_postgres_query, run_mysql_query

# PostgreSQL
results = run_postgres_query("SELECT * FROM users LIMIT 10")

# MySQL
results = run_mysql_query("SELECT COUNT(*) as total FROM orders")
```

### Excel Files
```python
from toolkits.xlsx_toolkit import read_xlsx_file, write_xlsx_file, get_cell_value

# Read a sheet as a list of dicts, keyed by the header row
rows = read_xlsx_file("report.xlsx", sheet_name="Summary")

# Write a list of dicts to a new workbook
write_xlsx_file("output.xlsx", [{"Name": "Alice", "Age": 30}])

# Read a single cell
value = get_cell_value("report.xlsx", "Summary", "A1")
```

### Cache System
```python
from agent_cache_system import save_to_cache, load_from_cache, get_cache_status

# Save operational context
save_to_cache("context.current_directory", "/home/user/project")

# Retrieve cached value
cached_dir = load_from_cache("context.current_directory")

# View cache status
status = get_cache_status()
```

### Statistics
```python
from components.stats_handler import RequestStatsHandler, StatsRenderer

# Stats are automatically collected and rendered after each request
# Use --no-stats CLI flag to disable
# Use \stats command to view historical statistics summary
```

### Human-in-the-Loop
```bash
# Start agent with HITL enabled (default).
# The default timeout is -1: no timeout — the agent waits for the user.
python agent-torvalds.py --hitl-enabled --hitl-method console

# Give the user 60 seconds to answer instead
python agent-torvalds.py --hitl-enabled --hitl-method console --hitl-timeout 60

# Start agent with HITL disabled
python agent-torvalds.py --hitl-disabled

# Runtime commands during execution:
# \hitl-status   - Show current HITL status
# \toggle-hitl   - Toggle HITL on/off
# \hitl-on       - Enable HITL
# \hitl-off      - Disable HITL
```

#### The `\question` command — a predefined HITL test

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

#### The manual test — the question of the agent and the password of root

The probes under `investigate/` measure the hidden typing **for** the
operator: they render the TUI into a buffer of their own and measure it
there.  The script below puts the operator in front of the thing and
asks *do you see it?*:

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

#### Timeout semantics

The default timeout is **`-1`**, which means **no timeout**: the agent waits
for the answer for as long as the human needs, and never falls back to the
default answer on a timer.

| Value | Meaning |
|---|---|
| `-1` (default) | **No timeout** — wait for the user indefinitely. |
| `0` | Expire immediately (useful for scripted runs). |
| `n > 0` | Wait at most *n* seconds, then use the default answer. |

The value is configured with `--hitl-timeout` or the `TORVALDS_HITL_TIMEOUT`
environment variable, and it applies uniformly to the agent question, the
console/whiptail prompt and the multi-window TUI.

### Chat History Manager
```python
from chat_manager import ChatHistoryManager, SessionType

manager = ChatHistoryManager()
manager.initialize()

# Inspect the current user and sessions
print(manager.current_user.username)
for session in manager.list_sessions():
    print(session.session_name, session.is_active)

# Create and switch to a dedicated session
session = manager.create_session(
    name="Postgres migration",
    session_type=SessionType.CUSTOM,
    metadata={"tag": "important"},
)
manager.switch_session(session.session_id)

# Messages stay isolated per session
manager.add_message("How do I set up PostgreSQL?", role="user")
print([m.content for m in manager.get_messages()])

manager.shutdown()
```

```bash
# Runtime commands inside the agent:
# \chat-sessions              - List all sessions
# \chat-select <session_id>   - Switch the active session
# \chat-create <name> [type]  - Create a session (single-word name)
# \chat-delete <session_id>   - Delete a session
# \chat-rename <id> <name>    - Rename a session
# \chat-info                  - Show the active session
# \chat-clear                 - Clear the active session's message history
# \chat-export [path]         - Print the content of the active session, or write it to a file
#                              (--buffer for the tail of it that reaches the model,
#                              --json for the machine-readable form)
# \chat-user                  - Show your own settings
# \chat-user get <key>        - Show one setting
# \chat-user set <key> <val>  - Change one setting
# \chat-user help             - List the settings and their ranges
#
# Note: \chat-create / \chat-rename split on whitespace, so use a single-word
# name there. The startup menu's "new <name>" form keeps the full name.
```

---

## Safety Guidelines

- **Tool-first**: Always use provided tools for calculations, file ops, SQL, etc.
- **Safety first**: Before any destructive action (delete, drop, modify production data), explicit confirmation is required
- **Clarity and transparency**: All actions are logged with clear messages
- **Context awareness**: Current directory, active databases, and running processes are tracked

---

## Contributing

Contributions are welcome! Please follow these guidelines:

1. Follow the existing code style and conventions
2. Add appropriate tests for new features
3. Update documentation for any new functionality
4. Ensure backward compatibility where possible
5. Submit pull requests with clear descriptions

---

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.

---

## Version History

See [CHANGELOG.md](CHANGELOG.md) for a detailed list of changes.

---

## Support

For issues, questions, or feature requests, please open an issue in the repository.
