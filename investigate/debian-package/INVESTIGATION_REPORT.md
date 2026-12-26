# Investigation Report: what does it take to ship Agent Torvalds as a Debian package?

The operator asked for the agent to be installable on Debian and its derivatives
with `apt`, as a `.deb` — one command, no `git clone`, no virtual environment
built by hand.  This report measures what stands between this tree and that
package: which of its dependencies the archive can supply, what a package would
weigh, what it would have to write at run time, and which of the obvious ways
to build it are forbidden before they are tried.

**Probe:** [`probe_packaging_readiness.py`](probe_packaging_readiness.py) —
read-only: it reads files, asks the local apt index and `dpkg` one question
each, and prints.  Add `--compress` for the payload row, which is slow.  It
writes nothing, installs nothing, and prints the paths of the machine as `~`
and `<repo>` so that the report carries neither.

---

## 1. The question

The question is narrow: *can this tree be turned into a `.deb`, and what does
that cost?*  It is asked before the work, because two of the answers change
the shape of the work rather than its detail:

1. **Whether the dependencies can be declared.**  The Debian way is
   `Depends: python3-foo` for everything the archive already has, and a
   package that does that is small, upgradeable and patched by the security
   team for free.  That route is only open if the archive has the packages.
2. **What the package must carry if it cannot.**  Then the tree arrives with
   its own copy of 110 distributions, and the question becomes how large that
   is and whether it is allowed at all.

Everything below is measured on the machine of the operator — Ubuntu 26.04 —
against **its** apt index.  The archive of Debian itself differs in detail
(package versions, and a few names), not in kind: the LlamaIndex family this
agent is built on is in neither.

## 2. The measurement

The probe's output, unedited, on the tree at the commit this report was
written against:

```
Probe: Debian packaging readiness - read-only, prints only.

--- the machine ---------------------------------------------------------
  PRETTY_NAME=Ubuntu 26.04.1 LTS
  VERSION_ID=26.04
  /usr/bin/python3 (the system one): Python 3.14.4
  the venv's python:        Python 3.12.3
  the interpreter running this probe: 3.14.4
  dpkg-buildpackage    present
  debhelper            absent
  dh_virtualenv        absent
  dpkg-deb             present

--- the declared dependencies against the apt index ---------------------
  whiptail                                   python3-whiptail             <not in the index>
  llama-index                                python3-llama-index          <not in the index>
  llama-index-core                           python3-llama-index          <not in the index>
  llama-index-llms-ollama                    python3-llama-index-llms-ollama <not in the index>
  llama-index-embeddings-ollama              python3-llama-index-embeddings-ollama <not in the index>
  llama-index-workflows                      python3-llama-index-workflows <not in the index>
  llama-index-instrumentation                python3-llama-index-instrumentation <not in the index>
  llama-index-storage-chat-store-postgres    python3-llama-index-storage-chat-store-postgres <not in the index>
  llama-index-vector-stores-postgres         python3-llama-index-vector-stores-postgres <not in the index>
  psycopg2-binary                            python3-psycopg2             2.9.11-1build1
  psycopg                                    python3-psycopg              3.3.2-1build1
  asyncpg                                    python3-asyncpg              0.30.0-1.1build2
  SQLAlchemy                                 python3-sqlalchemy           2.0.45+ds1-1build1
  mysql-connector-python                     python3-mysql.connector      9.5.0-1
  pgvector                                   python3-pgvector             <not in the index>
  PyYAML                                     python3-yaml                 6.0.3-1build1
  rich                                       python3-rich                 13.9.4-1.2
  requests                                   python3-requests             2.32.5+dfsg-1ubuntu1.1
  httpx                                      python3-httpx                0.28.1-1build1
  llama-index-embeddings-openai              python3-llama-index-embeddings-openai <not in the index>
  pygit2                                     python3-pygit2               1.19.1-1build1
  openpyxl                                   python3-openpyxl             3.1.5+dfsg-3
  pandas                                     python3-pandas               2.3.3+dfsg-3ubuntu1
  numpy                                      python3-numpy                1:2.3.5+ds-3ubuntu1
  trafilatura                                python3-trafilatura          <not in the index>
  lxml                                       python3-lxml                 6.0.2-1ubuntu0.1
  cssselect                                  python3-cssselect            1.4.0-1
  pytest                                     python3-pytest               9.0.2-4
  pytest-asyncio                             python3-pytest-asyncio       1.3.0-1
  asyncssh                                   python3-asyncssh             2.21.1-1
  pydantic                                   python3-pydantic             2.12.5-2
  routeros_api                               python3-routeros_api         <not in the index>

  declared distributions: 32
  the archive can supply: 19
  the archive cannot:     13
  and cannot, among them: whiptail, llama-index, llama-index-core, llama-index-llms-ollama, llama-index-embeddings-ollama, llama-index-workflows, llama-index-instrumentation, llama-index-storage-chat-store-postgres, llama-index-vector-stores-postgres, pgvector, llama-index-embeddings-openai, trafilatura, routeros_api

--- the closure a package would have to carry ---------------------------
  distributions installed in the venv: 110
  on disk: 458 MiB
  the largest five:
        64 MiB  pandas
        39 MiB  numpy
        38 MiB  mysql
        26 MiB  numpy.libs
        26 MiB  llama_index
  requirements-ci.lock: 105 pins, 0 hashes

--- the source: what ships and what stays behind ------------------------
  everything tracked                                     839 files   10.54 MiB
  a package would ship                                   427 files    5.97 MiB
  left behind: tests, investigations, docs               412 files    4.57 MiB

--- the entry point's imports: the tree is the package ------------------
  modules of this repository the entry point imports: 7
    agent_cache_system, agent_tool_retriever, agent_tool_selection, chat_manager, components, project_manager, toolkits
  third-party top-level modules: 2
    llama_index, rich

  run from a foreign cwd, with no PYTHONPATH:
    ModuleNotFoundError: No module named 'components'
  (python puts the directory of the script on sys.path, so the tree
   works from any cwd only while the entry script sits beside it)

--- the paths it writes at run time -------------------------------------
  the configuration              2 file(s)  components/config.py, components/skills.py
  the state file                 2 file(s)  components/state.py, components/state_view.py
  the cache                      1 file(s)  agent_cache_system.py
  the log directory              3 file(s)  components/config.py, components/file_logging.py, components/tui/log_routing.py
  XDG_CONFIG_HOME honoured       2 file(s)  components/config.py, components/state.py
  XDG_STATE_HOME honoured       1 file(s)  components/state.py

--- the programs it invokes, and who owns them --------------------------
  distinct programs named: 13
    git              x20  git
    bash             x2   bash
    ps               x2   procps
    which            x2   debianutils
    apt-cache        x1   apt
    apt-file         x1   absent
    dpkg             x1   dpkg
    env              x1   rust-coreutils
    gh               x1   gh
    kill             x1   procps
    pkexec           x1   pkexec
    sudo             x1   sudo-rs
    where            x1   absent

--- the agent's own privilege: a packaged tool that asks for root -------
  pkexec   named in  4 file(s)
    toolkits/linux-toolkit/privilege.py
    toolkits/linux-toolkit/agent_linux_toolkit.py
    toolkits/linux-toolkit/__init__.py
    toolkits/linux-toolkit/operations.py
  sudo     named in  8 file(s)
    toolkits/linux-toolkit/privilege.py
    toolkits/linux-toolkit/agent_linux_toolkit.py
    toolkits/linux-toolkit/__init__.py
    toolkits/linux-toolkit/operations.py
  apt      named in  1 file(s)
    toolkits/apt-toolkit/operations.py

--- end of the measurement --------------------------------------------
```

And the payload row, from the same probe with `--compress`:

```
--- the payload, compressed the way a .deb compresses it ---------------
  site-packages, uncompressed:    490 MiB
  packed with tar + zstd -3:      146 MiB
  ratio: 0.30
  (the .deb carries this plus the source, about 6 MiB)
```

### 2.1 What the numbers say

**The dependency declaration cannot be written.**  19 of 32 declared
distributions are in the archive; the 13 that are not include the whole
LlamaIndex family in use — the agent framework itself, its Ollama LLM and
embedding integrations, its PostgreSQL stores, its event system.  There is no
`python3-llama-index` to depend on, so `Depends:` on the archive cannot
describe this program today.  The same is true of `trafilatura` (the web
browser's extraction), `pgvector` (the Python side of the vector store),
`routeros_api`, and the `whiptail` PyPI wrapper.  The *binary* `whiptail` is in
the archive (`whiptail 0.52.25`) and is a different thing from the Python
wrapper the dialogs import: a package needs both.

**What replaces the declaration weighs 146 MiB packed, 490 MiB installed.**
The closure is 110 distributions.  The largest single item of the payload is
`pandas` at 64 MiB, and the MySQL driver — needed by one toolkit — is 64 MiB
in two pieces (`mysql` 38 MiB and `_mysql_connector…so` 26 MiB).  A `.deb` of
that size is a fact to state plainly rather than to argue with: the package
would be one of the largest things an operator ever installs from a terminal,
and the reason is a dependency tree, not the agent (whose own source is
6 MiB).

**The lock cannot carry the build.**  `requirements-ci.lock` has 105 pins and
0 hashes.  A vendored build from an unhashed lock is a build that cannot be
shown to install the same code twice.

**The tree is the package.**  The entry point imports seven modules of this
repository at top level (`components`, `project_manager`, `chat_manager`,
`toolkits`, `agent_cache_system`, `agent_tool_retriever`,
`agent_tool_selection`) and only two third-party top-level names
(`llama_index`, `rich`).  Run from a foreign working directory without
`PYTHONPATH`, it fails at once with `ModuleNotFoundError: No module named
'components'`: it works because python puts *the directory of the script* on
`sys.path`.  That single line decides the install layout — the tree goes in
one directory, and the command that starts it sits beside it or sets
`PYTHONPATH`.

**It is relocatable, and it writes where it should.**  No absolute `/usr`,
`/etc` or `/opt` path appears in the code, and the one path resolved from
`__file__` — `agent_skills_root()` in `components/skills.py` — points *into*
the tree (`assets/skills`), not out of it, so the tree runs from any directory
while it keeps its own shape: `assets/` has to ship beside `components/`, and a
package that leaves it behind installs an agent with no skills.  At run time it
writes the configuration to `~/.config/torvalds/config.toml` (honouring
`$XDG_CONFIG_HOME`), the state to `~/.local/state/torvalds/state.json`
(honouring `$XDG_STATE_HOME`), the cache to `~/.cache/torvalds`, and — only
when asked — the log into `~/.torvalds/logs`.  Nothing needs `/etc`, nothing
needs a system user, and nothing needs to run as a service: this is a
per-user interactive program, which is the easy half of packaging.

**The agent can ask for root, and the package must not.**  `pkexec` is named
in four files and `sudo` in eight, all inside `toolkits/linux-toolkit`; the apt
toolkit names apt in one.  That is a property of a *tool*, invoked by the
operator at run time, and it must never happen at install time.

**The model is not in the package, and cannot be.**  `ollama` is not in the
index; the default chat model is about 16 GB, fetched from outside the
archive.  The PostgreSQL extension, by contrast, is packaged
(`postgresql-18-pgvector 0.8.1`).

## 3. The root cause

There is no defect here, so the "root cause" is the shape of the constraint:
three facts that are individually ordinary and together decide the design.

1. **The framework is not in the archive.**  LlamaIndex is the program's
   skeleton, not an add-on; no amount of `Depends` will find it, and Debian
   Policy §4.13 — convenience copies of code already in the archive are not
   welcome — is about code that *is* there, so it does not forbid vendoring
   what is missing.  It does forbid vendoring the 19 that are not.
2. **The program is not a Python distribution.**  There is no `pyproject.toml`
   or `setup.py` at the root; the toolkits have one each, the agent itself
   does not.  `dh_python3` and `pybuild` build *modules* — `python3-foo`
   importable as `foo` — and this tree is a script plus seven top-level
   packages that are imported by their directory names.  Turning it into
   distributions is a restructuring, not a packaging step.
3. **The payload is 146 MiB packed and the lock is unhashed.**  Both are
   survivable for a package the operator installs from a file; neither is
   what an archive wants, and the second is not honest for a vendored build.

The consequence: the fastest correct route is a *self-contained* package that
carries what it needs, installed from a file rather than from a repository,
and a separate, larger project if it is ever to enter Debian itself.

## 4. The fix

Three designs were weighed against the measurement; the numbers above reject
two of them.

### Option A — a self-contained package built with `dh-virtualenv` *(recommended)*

`dh-virtualenv` is in the archive (1.2.2).  At build time it creates the
virtual environment from `requirements.txt` and installs it into
`/usr/lib/agent-torvalds/venv`; the tree goes to `/usr/lib/agent-torvalds/` and
the command to `/usr/bin/agent-torvalds`.  Because python puts the script's
directory on `sys.path`, a launcher of three lines is enough:

```sh
#!/bin/sh
exec /usr/lib/agent-torvalds/venv/bin/python \
     /usr/lib/agent-torvalds/agent-torvalds.py "$@"
```

What it costs and what it buys:

* **Size** — about 150 MiB installed to disk per release, `dpkg -L` listing
  110 distributions, and updates that replace all of them at once.  The 19
  distributions the archive already has are duplicated inside, and their
  security updates arrive only when a new package is built.
* **Isolation** — the operator gets exactly the versions that were tested,
  which for an agent whose framework moves fast is the point.
* **Trimming** — the `Depends` of the system libraries the payload duplicates
  (`python3-numpy`, `python3-pandas`, `python3-lxml`, `python3-pygit2`,
  `python3-psycopg2`, …) and a venv that sees them through
  `--system-site-packages` would cut roughly 130 MiB of the 490 — at the price
  of version skew between what was tested and what the archive ships.  I would
  take the skew for `pandas`/`numpy` only if the size proves to be the
  objection, and not before.
* **Splitting** — the MySQL driver alone is 64 MiB and serves one toolkit; a
  `Recommends`-style split (core, and a `-databases` package) is the cheapest
  64 MiB available, and is the second thing to do.

### Option B — a Policy-clean package with `Depends: python3-*` *(not now)*

This is the *destination* if the agent is ever to be in the Debian archive: the
package carries the 6 MiB of source, declares the rest, and the archive patches
each library once for everybody.  It is closed today by measurement: the
LlamaIndex family would have to be packaged first — by my count some forty to
sixty distributions, each with its own copyright, test and upload work.  It is
not "a few weeks of packaging"; it is the reason nobody has done it.

### Option C — a thin package that `pip install`s at install time *(rejected)*

A `postinst` that fetches from PyPI is not a package: it needs the network at
install time, which maintainer scripts may not assume, it breaks offline
installs and reproducible builds, and it installs to a path `dpkg` does not
own.  Rejected without experiment.

### The parts that are the same in every option

* **Version** from the release tag (`1.1.0` as of the branch
  `chore/release-v1.1.0`), not from the changelog heading.
* **`debian/copyright`** carries the MIT licence of the tree, and the licences
  of the 110 vendored distributions in Option A — a generated
  `copyright` file, not a hand-written one.
* **`Recommends`/`Suggests`**, from the measurement: `git` (named 20 times —
  the one program that is not optional), `whiptail`, `wl-clipboard` or
  `xclip` (the clipboard tools), `postgresql` + `postgresql-*-pgvector` for
  the chat store and the vector store, `gh`, `pkexec` for the privileged
  toolkit.  `ollama` is **not** a dependency of any kind: it is not in the
  archive, and it is a server the operator installs and feeds 16 GB of model.
* **`Suggests` nothing that must be configured before the first run**: the
  configuration is created by `--write-default-config` or on first start, in
  `$XDG_CONFIG_HOME/torvalds/config.toml`.
* **A man page** for `agent-torvalds`, generated from `--help`, because a
  package without one is a lintian warning and a program without one is a
  program nobody can find the flags of.
* **`SOURCE_DATE_EPOCH`** honoured by the build, and `dpkg` compression set to
  `xz` or `zstd` (dpkg ≥ 1.21.18 defaults to zstd; the file is what the target
  release supports, not what is newer).

## 5. Verification

What proves the package before it is published, in the order it is checked:

1. **`lintian`** on the built `.deb` — the mechanical part (missing man page,
   wrong permissions, an `Depends` that names a library not linked, a file in
   `/usr/local`), and the `debian/copyright` completeness check.
2. **`piuparts`** — install, purge, upgrade from the previous version, and
   `dpkg -L` leaving nothing behind but the files it declared.  This is where a
   package that writes into its own install directory is caught; this tree
   does not, per §2.1, and `piuparts` proves it rather than trusting it.
3. **A clean container** — `debian:trixie` and `ubuntu:26.04`, no venv, no
   Python packages installed by hand:
   `apt install ./agent-torvalds_1.1.0_amd64.deb` then
   `agent-torvalds --help`, then `agent-torvalds --write-default-config` and
   the file appearing in `$XDG_CONFIG_HOME`.
4. **A run without the network** — the agent starts, reaches its
   configuration, and fails only where the model server is missing, with the
   message that tells the operator to install Ollama.  A package that dies
   with a traceback at the first import is a package that was tested on the
   builder's machine.
5. **The path check of this repository** — `scripts/check_no_user_paths.py` over
   the tree and over the package contents: the `.deb` must not carry the home
   directory of whoever built it, in a file or in `debian/changelog`.
6. **The probe re-run** — `probe_packaging_readiness.py` against the built
   package's `dpkg -L` list once the `debian/` directory exists, so that the
   package's file list and this report's measurement do not drift apart.

The one check that cannot be automated is the first-run experience on a
machine with no Ollama: it is a person, a terminal, and the text the program
prints when nothing is there.

## 6. What is *not* in this change, and why

* **No `debian/` directory, no build.**  The report is the deliverable; the
  package is the next change, with its own branch and its own pull request, and
  it needs the operator's decision on the channel (§7) before the first file is
  written.
* **No restructuring into a Python distribution.**  `pyproject.toml` and a
  `python3-agent-torvalds` module would be the path to Option B, and it is a
  refactor of the import graph, not packaging.  It is deliberately out of
  scope of the first package, which does not need it.
* **No hashing of `requirements-ci.lock`.**  Needed before any vendored build
  is honest (105 pins, 0 hashes), and it is a change to the lock, its generator
  and CI — a separate change, and a prerequisite the report names rather than
  performs.
* **No answer for `ollama`.**  Not in the archive, 16 GB of model, a server
  the operator runs.  The package can document it and print a useful error; it
  cannot install it.  Whether to package the model download as an optional
  `-models` helper is a question for its own investigation.
* **No Debian archive submission.**  Option B is measured as closed, and a
  `.deb` for the operator and an entry in Debian are two products with two
  costs.  This report keeps them apart on purpose.
* **No change to the run-time paths.**  `~/.torvalds/logs` sits beside the XDG
  directories rather than inside `$XDG_STATE_HOME`, which is a wart a package
  would make visible.  Moving it is a change to a documented path
  (`docs/logging.md`) and would break the configuration of anyone who set
  `TORVALDS_LOG_DIR` — a separate change, not a packaging detail.

## 7. The recommendation to the operator

**Build Option A, and ship it from a file, not from a repository, first.**

The reasoning in one paragraph: the archive cannot supply the framework the
agent is built on, so the package must carry it; carrying it means 146 MiB
packed and 490 MiB installed, which is acceptable for a program installed once
by its operator and unacceptable as a first contribution to Debian.  A
`.deb` handed over as a file — `apt install ./agent-torvalds_1.1.0_amd64.deb` —
gives the operator the one thing that was asked for (one command, no venv, no
clone) at a cost that is honest and visible.

What that costs, in the order the work would be done:

| Step | What | Why first | Effort |
|---|---|---|---|
| 1 | Hash `requirements-ci.lock` | a vendored build from an unhashed lock cannot be reproduced | ~1 hour |
| 2 | `debian/` with `dh-virtualenv`, launcher, man page, generated `copyright` | the package itself | ~1 day |
| 3 | `lintian` + `piuparts` + the clean-container test | what makes it a package rather than an archive of a venv | ~half a day |
| 4 | Split the database drivers into a second package | 64 MiB of the payload for one toolkit | ~2 hours |
| 5 | Publish: a plain file, and a GitHub release that carries it | the delivery channel, decided by the operator | — |

**What I would not do**, and the operator should hear it as a recommendation
with a price: do not attempt the Policy-clean package (Option B) as a first
step.  It is forty to sixty distributions of upstream work before the agent's
own package can be written, and the agent — whose framework moves faster than
any distribution's freeze — would be pinned to versions it cannot use.  If it
is ever wanted, it is a project of its own, and this report is the measurement
that says how large.

**What would change the recommendation.**  Two measurements, both cheap, would
move me: (a) if the split of step 4 and the `--system-site-packages` trimming
bring the package under ~60 MiB packed, then a small package is possible and
the vendoring objection loses most of its weight — worth measuring before the
build is written; and (b) if `llama-index` ever enters Debian, Option B becomes
a refactor rather than a campaign, and the report should be read again.

---

## 8. Addendum — Option D: the package carries code, the machine grows the environment

**This section revises the conclusion of §7.**  The measurement of §2 stands
unchanged — 19 of the 32 declared distributions in the archive, 13 not, a
closure of 110 — and so does the work of §5.  What changed is the constraint
the operator set after reading §4, and it is a constraint the report had not
weighed, because §4 assumed the choice was between *declaring* the
dependencies and *carrying* them.

**The design, in the operator's words.**  The `.deb` ships the application and
no Python dependency at all: no venv, no vendored distributions.  The payload
goes to `/opt/agent-torvalds/`, and a symlink in `/usr/local/bin` puts the
command on `$PATH`.  A script at the end of the installation creates the
virtual environment and installs what `requirements.txt` names; the launcher —
`agent-torvalds`, the same name as the command — can build it again, and
`--update` refreshes the packages inside it.  The system-level dependencies are
declared by the package, not installed by hand.  The network is assumed to be
available for the installation.

**What it wins.**  The package carries the tracked tree, 13 MiB, and nothing
else: `dpkg -L` lists something a person can read; no distribution the archive
already patches is copied inside it; `debian/copyright` stays one licence
rather than a hundred and ten; an update is a small file rather than 146 MiB;
and a purge leaves nothing behind.  The 19 of §2 that the archive supplies are
supplied by the archive, which is what §4's Option B wanted, without waiting
for the 13 that are not.

**What it does not win.**  The environment still weighs what it weighed — the
same 110 distributions, the same 490 MiB — it is simply built on the machine of
the operator instead of shipped to it, and it lives where `dpkg` does not own
it.  The saving is in the package, not on the disk, and a report that claimed
otherwise would be selling something.  The installation also stops being
instantaneous: `apt install` now takes as long as 490 MiB over the network
takes, and that wait is the price of the whole design.

### 8.1 Three corrections the design needed

**A maintainer script may not fail the installation.**  "The network is
available" removes the objection of §4 to Option C, which was the air-gapped
machine.  It does not remove this one: a `postinst` that returns non-zero
leaves the package in `iF`, and every later `apt install` or `apt upgrade` on
that machine complains until somebody runs `dpkg --configure -a`.  A PyPI
failure, a proxy that answers slowly, a Ctrl-C two minutes into the download —
none of them may damage the package manager of the operator.  So `postinst` is
best-effort: it logs, it prints what to run, and it exits 0.

```sh
# debian/agent-torvalds.postinst — never returns non-zero
mkdir -p /var/lib/agent-torvalds
/usr/local/bin/agent-torvalds --setup-venv >>/var/log/agent-torvalds-setup.log 2>&1 \
    || echo "agent-torvalds: dependencies deferred; run 'sudo agent-torvalds --update'" >&2
exit 0
```

The same path serves `--update`: one implementation of "make the environment
match the lock", not two.

**No `.pyc`-only payload.**  The first draft shipped bytecode and no sources.
Measured on the machine of this report: `/usr/bin/python3` is 3.14.4 and the
venv's interpreter is 3.12.3, and their bytecode magics differ —
`b'+\x0e\r\n'` against `b'\xcb\r\r\n'`.  A `.pyc` of one is not refused by the
other: it is *ignored*, the source to fall back to is not there, and the import
fails with a message that names neither the version nor the file.  The package
would be welded to one Python minor — `Depends: python3 (>= 3.14), python3
(<< 3.15)`, rebuilt per distribution release, broken by an interpreter upgrade
— and it would buy nothing: bytecode decompiles back to near-source, names and
docstrings included.  What it would cost is the line numbers in a traceback,
`inspect.getsource`, a local patch, and the ability of the operator to read the
code that drives `pkexec` and the root-capable toolkits.  For 13 MiB of source
that is not a trade, so the package carries the `.py` files.

**The venv is state, not package content.**  Under `/opt/agent-torvalds/` the
environment would sit in a directory `dpkg` owns: `dpkg -L` would list a tree
that changes behind its back, `piuparts` would catch it, a purge would leave
490 MiB behind, and an upgrade would fight the `pip` that ran before it.  The
§2.1 finding — this tree writes nothing into its own install directory —
should stay true of the package, so the environment goes to
`/var/lib/agent-torvalds/venv-<version>`, which `dpkg` neither owns nor needs
to, and whose name carries the version so that an upgrade cannot leave a stale
environment underneath new code.

### 8.2 Where it lives

| Path | Owner | Contents |
|---|---|---|
| `/opt/agent-torvalds/` | dpkg | the sources and the launcher; nothing that changes at run time |
| `/var/lib/agent-torvalds/venv-<version>` | not dpkg | the environment, built from the hashed lock |
| `/usr/local/bin/agent-torvalds` | dpkg | symlink to `/opt/agent-torvalds/agent-torvalds` |
| `/usr/share/man/man1/agent-torvalds.1` | dpkg | the man page of §4 |

**The symlink does not break the imports.**  §2.1 rests on python putting the
directory of the script on `sys.path`, so a symlinked entry point had to be
tested rather than assumed.  It was: on 3.14.4 and on the venv's 3.12.3,
`sys.path[0]` is the *resolved* directory, `/opt/agent-torvalds`, and the seven
top-level imports of §2.1 resolve.  `__main__.__file__` still reports the
symlink path, so an entry point that built a path from it would look in
`/usr/local/bin`; it does not — the entry point does not mention `__file__`,
and the one module that builds a path from it calls `.resolve()`.  A three-line
wrapper that `exec`s the absolute path is the habit to keep if that changes.

**`/usr/local/bin` is the operator's choice, and it is recorded with its
cost.**  The FHS gives `/usr/local` to the administrator, Policy expects a
package's command in `/usr/bin`, and a symlink there can be wiped or shadowed
by the operator's own work — lintian has something to say about each of `/opt`
and `/usr/local/bin`.  The operator made the call, this package is handed over
as a file and never submitted, and the choice matches the machine it is built
on, where four dpkg-owned packages already install into that directory.  What
matters for the package is that the symlink is dpkg's file, so a purge removes
it, and that only the command's discoverability depends on it.

**`--update` needs root.**  The environment is in `/var/lib`, owned by root and
first built by `postinst` running as root.  A later refresh is
`sudo agent-torvalds --update`, and the launcher must say so in one line rather
than let `pip` print a permission error.

### 8.3 What the network makes load-bearing

`requirements.txt` has 32 requirements and **0 pins** — every one is a `>=`
range — and `requirements-ci.lock` has 105 pins and **0 hashes**.  Once the
dependencies are fetched at install time, the hash in the lock is the only
thing that says what code arrived: the `.deb` is verified as a package, and the
distributions it no longer carries are not covered by that verification.  So
the lock must become `--require-hashes`-complete, must be shipped inside the
package, and the install must be `pip install --require-hashes
--only-binary=:all:` — wheels only, so that no compiler is needed on the
machine of an operator and `python3-dev` never enters `Depends:`.  A mismatch
is a failure with a readable message, never a retry.

### 8.4 What the package declares

| Field | Contents | Why |
|---|---|---|
| `Depends` | `python3`, `python3-venv` | the launcher cannot build an environment without them |
| `Recommends` | `postgresql`, `postgresql-18-pgvector`, `git`, `whiptail` | the stores and the tools the agent uses when they are present |
| `Suggests` | `wl-clipboard` or `xclip`, `gh`, `pkexec` | one toolkit each, invoked by the operator |
| neither | `ollama` | not in the archive; a server and 16 GB of model, documented and never installed by the package |

`python3-dev` and `build-essential` are deliberately absent: the lock names
wheels, and a build that would need a compiler fails in CI rather than on the
machine of the operator.

### 8.5 What the package must prove

The checks of §5 still apply — `lintian`, `piuparts`, the clean container, the
path check — and five more belong to this design.

1. **The second run is a no-op.**  The launcher, run twice, does not reinstall;
   `--update` against an unchanged lock changes nothing.  An environment
   rebuilt on every start is an environment nobody can debug.
2. **A failed fetch leaves `apt` healthy.**  Cut the network in a container,
   install, and check that `dpkg` is not left with a package to configure and
   that the second attempt, network restored, succeeds.
3. **The purge is clean.**  `piuparts` with the environment present: it removes
   `/var/lib/agent-torvalds/`, and it removes the symlink in `/usr/local/bin`
   with the rest of the package's files.
4. **`dpkg -L` names the payload and nothing else.**  No file of the
   environment, no file written by the launcher at run time, and the symlink
   present and correct.
5. **The environment is version-keyed.**  Upgrade the package over the running
   one and check that the new version builds its own environment instead of
   importing from the one the old version left.

The clean container of §5 gains a step: the first run of `agent-torvalds` in
`debian:trixie` *is* the installation of 110 distributions, and how long it
takes, and what it prints while it takes it, is part of what the package
delivers.

### 8.6 The order of the work

| Step | What | Why first | Effort |
|---|---|---|---|
| 1 | Hash `requirements-ci.lock` | the only integrity check on what the installation fetches | ~1 hour |
| 2 | `debian/` without `dh-virtualenv`: sources into `/opt`, launcher, symlink, man page, lock, `postinst` | the package itself | ~1 day |
| 3 | `lintian` + `piuparts` + the clean container + the five checks of §8.5 | what makes it a package rather than a tree in a file | ~half a day |
| 4 | Publish: a plain file, and a GitHub release that carries it | the channel, decided by the operator | — |

Two steps of §7 disappear: the split of the database drivers, because there is
nothing carried to split, and the `--system-site-packages` trimming, because
there is nothing duplicated to trim.  The two remain available later, as a
measurement of the environment that the first run builds.

### 8.7 What would send it back to the table

**An air-gapped machine** among the targets — the design then needs a
documented offline path that takes a prebuilt environment, and without it the
answer is Option A.  **A lock that cannot be hashed**, a distribution without a
wheel or one whose artefact changes between fetches, because then the
installation is not reproducible and this design is less honest than the one it
replaced.  **`llama-index` entering Debian**, which would reopen Option B for
everything at once.

It is not a route into the archive, any more than A is: a package that installs
from PyPI at installation time is not a package Debian accepts, and the layout
of §8.2 adds a second reason to the first — `/opt` and `/usr/local/bin` are
both outside the place Policy expects a distribution to live.  This design is
smaller and more readable than A, not more acceptable, and the two products
stay apart, as §6 says.

### 8.8 The recommendation, revised

**Build D.**  On the operator's assumption — the network is available, the
machine is theirs, the program is installed once — it is the better package:
small enough to hand over, free of the duplication that A cannot avoid,
installed under `/opt` with one symlink on `$PATH`, with sources that the
person running the agent can read and patch, and an environment repaired with
one command instead of reinstalled from a file.  Option A stays the answer for
a machine that must be installed without the network, and §8.7 says what to
build for the day both are needed.

The cost, stated once: the first run needs PyPI, and the program is not usable
until it succeeds.
