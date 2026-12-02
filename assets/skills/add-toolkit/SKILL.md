---
name: add-toolkit
description: Add a new toolkit to this project. Use it when the user asks for a new group of tools, a new integration, or a new module of tools that the agent should be able to call.
---

# Add a toolkit

A toolkit is a **reusable library plus a thin adapter** for the agent.  The
library half knows nothing about the framework the agent is built on; the
adapter is the only module that imports it.

The procedure is the same in every project that carries toolkits, and it
has two halves: **the pattern of the project** — the shape its toolkits
already have — and **the four obligations** every one of them carries.

## Find the pattern first

Before writing a line, read one of the toolkits the project already has.
It shows, better than any description, where each obligation is met:

| what to find | where it is |
|---|---|
| the folder that holds the toolkits | the directory the existing toolkits live in |
| the shape of one toolkit | an existing toolkit: its files, its metadata, its tests, its README |
| the package that makes a toolkit importable | the file that registers the import names |
| the place where the tests are collected | the test configuration of the project |
| the place where the adapter is registered | the module that hands the tools to the agent |

Copy the shape of an existing toolkit.  A toolkit that does not look like
the others of its project is a toolkit nobody finds.

## The four obligations

### 1. The import name

A folder name is not always a valid identifier, and a package that cannot
be imported cannot be used.  The project solves this — a registry of
aliases, a mapping in the package of the toolkits — and the new toolkit
joins it **the way the existing ones do**: the same registry, the same
shape, the same guard.

The alias is a **literal**, on purpose: a computed alias is invisible to
every static reader, and a tool that cannot resolve the name reports it as
missing.

### 2. The tests

The test configuration of the project collects the directories it lists,
and **nothing else**.  A toolkit whose test directory is not listed is
never run, and the gate of the project cannot see a break in it.

Add the test directory of the new toolkit to that list, the way the other
toolkits are listed in it.

### 3. The package metadata

The folder of the toolkit **is** the package, so the mapping from the
package name to the folder is spelled out in the metadata of the project.
Copy the metadata of an existing toolkit and change the name — including
the test options the toolkit needs, when the existing ones carry them.

### 4. The registration

The adapter is imported **behind a guard**, so that a missing toolkit
degrades gracefully instead of breaking the boot of the agent.  Register
the new adapter the way the existing ones are registered: the same guard,
the same call that returns the tools.

## The checks

```bash
<the test command of the project> <the tests of the new toolkit>
<the interpreter of the project> -c "from <the package of the toolkit> import <something>"
<the interpreter of the project> -c "from <the adapter of the toolkit> import <the call that returns the tools>; print(len(<the call>()))"
<the gate of the project>
```

The last one is the one that decides: the new failures must be `0`.

## The rules

* **The library half imports no framework.**  That is what makes the
  toolkit usable on its own, and what keeps the import of the toolkits
  from pulling the framework into the process.
* **The tools are documented** — in the README of the toolkit: what each
  tool does, and what it needs.
* **The configuration is read at import time only if it must be**, and a
  missing configuration file degrades the toolkit instead of breaking it.
* **The changelog entry carries the reason**, not only the list of the
  tools.
