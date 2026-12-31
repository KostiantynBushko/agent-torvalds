# Skills — procedures the agent loads on demand

A **skill** is a procedure that is too long to keep in the prompt and too rare
to be worth a tool: *how this project is deployed*, *the checklist before a
release*, *the way this database is migrated*.  The agent reads the skill when
the task calls for it, and does not carry it in the prompt the rest of the
time.

The agent ships with **five** skills of its own — the procedures that any
software project needs — and the feature costs a **constant**: the schemas
of three tools and one line in the prompt, whether there are two skills or
two hundred.

---

## The format

A skill is a directory with one file in it:

```
<root>/<name>/SKILL.md
```

The file opens with a **frontmatter** block and carries the procedure in its
body:

```markdown
---
name: deploy
description: Deploy this project to the remote host over SSH.
---

# Deploy

1. Check that the tests pass: `pytest -q`.
2. Build the image: `docker build -t app .`.
3. Push it and restart the service on the host.
```

| field | what it is |
|---|---|
| `name` | the name the model uses to ask for the skill.  It defaults to the name of the directory |
| `description` | one line, telling the model **when** the skill is worth loading.  This is the line the model reads first — write it for that |

The body is the procedure itself.  Write it as instructions to the agent, not
as a document for a human.

---

## Where the skills live

The roots are read in the order of their **priority** — a root that comes
later replaces a skill of an earlier root that carries the same name:

| root | what it holds |
|---|---|
| `<agent>/assets/skills` | the skills that **ship with the agent** |
| `~/.config/torvalds/skills` | your own skills, next to the configuration file |
| the roots of the `skills.dirs` option | packs of skills that come from elsewhere: a third-party repository, a shared folder |
| `<project>/skills` | the skills of the **project itself** — a third-party repository may ship procedures of its own under that name |
| `<project>/.torvalds/skills` | the **local** skills of the project — what you write on this machine, and what the agent copies into it |

A skill of the project **overrides** a skill of yours with the same name: the
project is the more specific context, and a procedure that is part of the
project is the one that describes it.

The agent looks for the folders **under the path of the project it works in**,
at start-up, and the local folder of the project wins over everything else.
The rule is the same for every project: a **third-party** repository brings
its own procedures under its own `skills` folder, they are found, and they
override the ones of the operator with the same name.

### The assets, the folder of the project, and the folder of the agent

The three folders are **separate on purpose**:

| folder | what it holds | is it tracked? |
|---|---|---|
| `assets/skills/` | the procedures that **ship with the agent** — `develop`, `run-tests`, `release`, `investigate`, `add-toolkit` | **yes** — they are a part of the product |
| `<project>/skills/` | the procedures of the **project itself** — what a third-party repository ships under that name | **it belongs to the repository** — the agent never writes into it |
| `<project>/.torvalds/skills/` | the procedures of **this** project on **this** machine — what the operator wrote, what was copied into it | **no** — the folder is local |

The folder of the agent is created at the start-up, by the **project
manager**, and it is kept out of git: what a project holds on this machine is
the work of the machine, and it is never published.  The rule is written into
the `.gitignore` of the project — unless the repository **tracks** a page of
the folder, which is the case of a repository that ships procedures of its own
under that name.  A repository that owns a page keeps it.

The rule is the **folder** — `.torvalds/` — and not a page of it: the
skills, the artifacts of a run and the index of the project are all inside it,
and excluding a directory excludes its whole subtree, so one line covers the
pages of today and whatever a later version writes there.  In the `.gitignore`
of this repository the rule is `**/.torvalds/`, because a pattern with a slash
in the middle is anchored to the level of the file that holds it: the leading
`**/` matches the root of the repository *and* the project it carries as a
subfolder (#175).

The folder is named **after the agent** — `.torvalds/skills` — and not
`skills`.  A third-party repository may carry a `skills` folder of its own,
and a folder of the agent under the same name would take those procedures
for its own — and would keep them out of git while the repository owns
them.  With the two folders apart, both are read: the procedures of the
repository are found, and the copy of the agent wins over them.

The split is what lets the agent be developed with itself: the folder of
the project of this repository is gitignored, and the skills that ship with
the agent are tracked under `assets/skills/`.  The two never stand in each
other's way.

### The folder of the older layout

The local folder of the skills used to be `<project>/skills`.  A project
that was worked in carries the procedures of its operator in it, and the
repository **ignored** that folder — that is how the agent kept it local.
The start-up moves it into `.torvalds/skills`, and says so.

A folder that the repository **tracks** is left alone: it belongs to the
repository, and the procedures it ships are read where they stand.  So is a
folder that the repository does not ignore — that one was never the folder
of the agent.

Extra roots are added with the **option** `skills.dirs` of the `[skills]`
section of the configuration file — a list of directories separated by a
colon:

```toml
[skills]
dirs = "~/.config/torvalds/skills:/opt/shared/skills"
```

The option **adds** roots; it never removes one.  Your own skills and the
skills of the project are looked for whatever the option says.

---

## The skills that ship with the agent

This repository carries five skills of its own, under `assets/skills/`.  They
are the procedures that **ship with the agent** — the ones that are too long
to keep in the prompt and too rare to be worth a tool:

| skill | what it is for |
|---|---|
| `develop` | the order of a change, from the request to the pull request |
| `run-tests` | how to run the suite of a project, and how to read a run that carries known failures |
| `release` | the release checklist, and the places where a project declares its version |
| `investigate` | the shape of an investigation folder, and the rule that the probe is read-only |
| `add-toolkit` | how a toolkit is added to a project that gives the agent tools |

They are found by the **assets** of the agent, so they are loaded wherever
the agent works.  A skill of the operator with the same name overrides them,
and a skill of the project overrides both: the procedure of the project is
the one that describes the project.

To work on one of them **in this project**, copy it into the folder of the
project — the `install_skill` tool does it, and the copy is the one that
wins:

```
>>> install_skill(name="develop")
The skill 'develop' was copied into the project, under
'.torvalds/skills/develop'.  It wins over the one it was copied from.
```

### A skill travels

A skill is a **procedure**, and a procedure is only useful where the things
it speaks of exist.  So a skill names **no file of the repository it ships
in**: the gate script, the baseline of the suite, the files that declare
the version, the layout of the toolkits — none of them is written down.

What a skill names instead is one of two things:

| what it names | what it is |
|---|---|
| a **convention** | a name that a kind of project may use — a `CHANGELOG.md`, a `pyproject.toml`, a `README.md` |
| a **place to look** | where the file of the project is found — the workflow files, the task file, the scripts folder |

The agent reads the name from the project it works in.  That is what makes
the skill reusable: the procedure holds in the next project too, because it
never assumed this one.

The rule is checked by `scripts/check_skill_portability.py` — a script, so
that a **third-party** repository can run it on the skills it ships:

```bash
python scripts/check_skill_portability.py
python scripts/check_skill_portability.py /path/to/other/project
```

and by `tests/test_project_skills.py`, which runs it over `assets/skills/`.

### A skill names only a portable skill

The skills of this project are of two kinds:

| kind | what it describes | what it may name |
|---|---|---|
| **portable** | a procedure of **any** software project — `develop` is the one | **nothing** |
| **of a kind** | a procedure of every project of that kind — a project with a gate (`run-tests`), a project with a release (`release`), a project that keeps investigations (`investigate`), a project that gives the agent toolkits (`add-toolkit`) | a portable one |

The coupling runs one way only.  A skill of a kind may name a portable one
— `add-toolkit` may say that the change is carried through `develop` — and
a portable one names **none** of them.  A skill that names a skill of a
project cannot leave that project: it points the agent at a procedure that
is not there.

The reason is in the two kinds themselves.  `develop` describes the order of
a change in *any* software project, and the procedures it pointed at were
the facts of this repository — the failures of its suite, the files that
declare its version, the layout of its toolkits.  The portable skill names
the **tools** instead — `list_skills` and `activate_skill` — and the skill
that covers the task: the catalog is fetched on demand, and the agent reads
the description of a skill before it loads it.

The rule is checked by `tests/test_project_skills.py`: every name that a
skill carries must be a portable one.

`tests/test_project_skills.py` guards them.  The feature skips a skill that
cannot be read — the right behaviour for a skill the operator writes on the
machine, but it makes a broken skill in the **repository** invisible.  The
tests are the eyes for that case.  They check that every skill is found,
that each one has a name and a description, that the description says
*when* the skill is worth loading, that the body fits into the limit the
feature cuts it to, that no skill carries the path of a home directory,
that no skill names a file of this repository, and that a skill names only
a portable one.

---

## Managing the skills

A skill is a **file**, not a command: nothing registers it and nothing
enables it.  It is there, and the agent finds it when it starts.

| | what |
|---|---|
| **add** | a folder with a `SKILL.md` in it, under one of the roots |
| **copy into the project** | `install_skill` — the skill is written into `<project>/.torvalds/skills/`, and the copy wins |
| **change** | edit the `SKILL.md` — it is read again at the next start |
| **remove** | delete the folder |
| **override** | a skill of the project replaces a skill of the operator with the same name |

**What the agent found** is announced when it starts:

```
Skills: 5 available (the catalog is loaded on demand): add-toolkit, develop, investigate, release, run-tests
```

A skill that is missing from that line is not under a root the agent
reads — check the roots with the `\config` command:
`\config skills.dirs`.

**A broken skill is skipped, not fatal.**  A `SKILL.md` that cannot be
read, or one without a name, is left out and the agent boots anyway.  The
reason is in the log.

**Without the agent**, the skills of this machine can be listed from a
shell — the same discovery, the same roots, without a model and without a
token:

```console
$ .venv/bin/python -c "from components.skills import discover_skills, default_skill_roots; print([s.name for s in discover_skills(default_skill_roots())])"
['add-toolkit', 'develop', 'investigate', 'release', 'run-tests']
```

The first root is the **assets** of the agent — the skills that ship with
it — and the last one is the `.torvalds/skills` folder of the directory the
command runs in, so the command belongs to the root of the project.

---

## How the agent uses them

The agent gets three tools:

| tool | what it does |
|---|---|
| `list_skills` | returns the catalog — the name of every skill and what it is for |
| `activate_skill` | returns the body of one skill, cut to the token limit |
| `install_skill` | copies a skill into the `.torvalds/skills` folder of the project, where it wins over the one it was copied from |

The third tool is the one that fills the folder of the project: the skills
that ship with the agent are in the assets, and a copy of one of them — or
of a third-party skill — is written into the project when the operator asks
for it.  A copy that is already there is not written again, unless the
copy is asked for with `overwrite`.

The **catalog is not in the prompt**.  It is fetched when the model asks for
it, so the prompt does not grow with the number of skills you write.  The
prompt carries one line, and only when there is at least one skill:

```
### Skills

Procedures for tasks that need one are available on this machine.
Call `list_skills` to see what there is, and `activate_skill` to load the
instructions of the one you need, before you start the task it covers.
```

The measurement is in
[`investigate/agent-skills/INVESTIGATION_REPORT.md`](../investigate/agent-skills/INVESTIGATION_REPORT.md):
a catalog of twenty skills in the prompt costs **1083 tokens on every
request** — 16.5% of the prompt budget of an 8192-token window.  As it is
implemented, the feature costs **385 tokens**, whether you have one skill or
fifty.

---

## The settings — four options in the configuration file

The feature is steered by **four options**.  They live in the
**`[skills]` section** of the configuration file —
`~/.config/torvalds/config.toml`:

```toml
[skills]
enabled = true
dirs = "~/.config/torvalds/skills:/opt/shared/skills"
catalog_in_prompt = false
body_token_limit = 2400
```

**They are options in a file, not commands.**  There is no `skills`
command to type at a shell, no `skills enable` to run, and nothing to
register: the four names below are **lines in the `[skills]` section of
the configuration file**.

One option, four ways of naming it — only the last one is a command:

| | `body_token_limit` |
|---|---|
| **the option in the file** | `body_token_limit` — the line inside `[skills]` |
| **the dotted name** | `skills.body_token_limit` — `skills` is the section, `body_token_limit` is the option inside it |
| **the environment variable** | `TORVALDS_SKILLS_BODY_TOKEN_LIMIT` — the layer above the file |
| **the command** | `\config skills.body_token_limit 4000` — the agent's way of writing the option into the file |

The dotted name is the way the option is **named** everywhere else: it is
the name the `\config` command prints it under, and the name it writes it
with.  The command is a convenience — the file itself is what the agent
reads.

| option (the dotted name) | default | what it does |
|---|---|---|
| `skills.enabled` | `true` | the feature as a whole |
| `skills.dirs` | *(the defaults)* | where the skills are looked for |
| `skills.catalog_in_prompt` | `false` | put the catalog in the prompt after all |
| `skills.body_token_limit` | `2400` | how many tokens the body of a skill may take |

### How to change them

Three layers, and the one that is highest wins:

| layer | how | wins over |
|---|---|---|
| **the environment variable** | `export TORVALDS_SKILLS_BODY_TOKEN_LIMIT=4000` | the file |
| **the configuration file** | edit the option in the `[skills]` section of `~/.config/torvalds/config.toml` | the default |
| **the built-in default** | nothing to do | — |

The **assets** of the agent are not a setting: they are always read, and
they are the lowest priority of the roots.  The folders of the project are
not settings either: they are created at the start-up, and the local one is
the last root.

Every option has its environment variable:

```bash
export TORVALDS_SKILLS_ENABLED=true
export TORVALDS_SKILLS_DIRS="$HOME/.config/torvalds/skills:/opt/shared/skills"
export TORVALDS_SKILLS_CATALOG_IN_PROMPT=false
export TORVALDS_SKILLS_BODY_TOKEN_LIMIT=2400
```

And there is **one command of the agent** that writes the file, from
inside the chat — `\config`.  It belongs to the agent, not to the skills,
and it writes **any** option of the configuration file, not only these
four:

```
>>> \config skills.body_token_limit 4000
skills.body_token_limit is now 4000
  written to ~/.config/torvalds/config.toml
```

`\config` on its own shows every setting with the value that won and the
layer it came from; `\config skills.body_token_limit` shows that one in
detail.  The command works in the classic REPL and in the multi-window
TUI.

### When a change takes effect

The options of the skills are read **when the agent starts**, together
with the model and the logging.  A change therefore applies on the **next
start** — the `\config` write is persistent, and the restart is what
picks it up.

### The four recipes

Every recipe is **an option in the `[skills]` section** of the
configuration file.  The last column is the `\config` command that writes
it — the same change, typed into the chat.

| I want to… | the option | the line in the file | the command |
|---|---|---|---|
| turn the feature off | `skills.enabled` | `enabled = false` | `\config skills.enabled false` |
| add a pack of skills from elsewhere | `skills.dirs` | `dirs = "/opt/shared/skills"` | `\config skills.dirs /opt/shared/skills` |
| let the model see the catalog without a tool call | `skills.catalog_in_prompt` | `catalog_in_prompt = true` | `\config skills.catalog_in_prompt true` |
| let a long procedure through | `skills.body_token_limit` | `body_token_limit = 6000` | `\config skills.body_token_limit 6000` |

The value of `skills.dirs` is a list of folders separated by a colon —
`~/.config/torvalds/skills:/opt/shared/skills` — and among those packs the
**last** one wins when two of them carry a skill with the same name.  The
local skills of the project win over every pack: the option adds roots, it
never removes one.

### `skills.catalog_in_prompt`

An option of the `[skills]` section — a line in the configuration file:

```toml
[skills]
catalog_in_prompt = false
```

Off by default, and the reason is the measurement above: the catalog is paid
by **every** request, whether the run touches a skill or not.

Turn it on when you would rather have the discoverability than the room —
a model that has the catalog in front of it does not have to ask for it.  The
catalog is then in the **compact** form (one line per skill, 26 tokens per
skill instead of the 45 of the XML shape), and the cost is still paid by every
request.

### `skills.body_token_limit`

An option of the `[skills]` section — a line in the configuration file:

```toml
[skills]
body_token_limit = 2400
```

The body of a skill is loaded into the conversation, so it has to have a
limit: one long procedure would otherwise fill the window on its own.  A body
that is too long is cut, and the cut is marked, so the model knows it is
reading a part of the procedure:

```
[the skill was cut here — it is longer than the limit; the full text is in
the file named above]
```

The full text is always on disk, and the path of the file is in the message
the model receives.

---

## Writing a skill that works

The description is what the model reads when it decides.  Say **when** the
skill applies, not only what it does:

| weak | strong |
|---|---|
| `description: Deployment` | `description: Deploy this project to the remote host over SSH. Use it when the user asks to publish, release or ship.` |

The body is instructions to the agent.  Short steps, the commands to run, and
the things that must not be skipped:

```markdown
---
name: release
description: Prepare and publish a release of this project. Use it when the
  user asks to release, publish or ship a version.
---

# Release

1. Run the tests: `pytest -q`.  Do not go on when they fail.
2. Update the version in `pyproject.toml` and in `CHANGELOG.md`.
3. Commit: `git commit -am "release <version>"`.  **Never push** — the
   operator pushes.
```

---

## The tools of the agent, and the skills

The skills are **not** the tool retriever.  The retriever picks the tools
that match the query (eight of them, out of twenty-seven); the skills are
always there, because the model cannot ask for a skill it cannot see.  The two
lists are merged, and the cost of the skill tools is counted with the other
tool schemas by the context guard.

Why the skill tools cannot be picked by the retriever, and what the body of a
skill costs once it is loaded, are in
[`docs/skills-in-the-agent.md`](skills-in-the-agent.md).

---

## See also

* [`docs/skills-in-the-agent.md`](skills-in-the-agent.md) — how the agent carries a skill, and what its body costs
* [`investigate/agent-skills/INVESTIGATION_REPORT.md`](../investigate/agent-skills/INVESTIGATION_REPORT.md) — the measurement, and the design
* [`investigate/agent-skills/PROPOSAL.md`](../investigate/agent-skills/PROPOSAL.md) — what the change does
* [`investigate/skills-in-function-agent/INVESTIGATION_REPORT.md`](../investigate/skills-in-function-agent/INVESTIGATION_REPORT.md) — where a skill has to live, and what it costs
* [`components/skills.py`](../components/skills.py) — the library half
* [`components/skills_tools.py`](../components/skills_tools.py) — the three tools
* [`project_manager/skills_dir.py`](../project_manager/skills_dir.py) — the folder of the agent, the rule that keeps it local, and the move of the older layout
