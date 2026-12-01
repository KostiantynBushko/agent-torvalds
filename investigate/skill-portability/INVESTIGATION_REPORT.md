# Investigation Report: How much of this repository do the skills of this repository name?

The question was asked by the operator on 2026-11-30, with the skills of
the project in hand: they are too coupled to the project, and they have to
travel — the skills of a **third-party** repository are to be loaded the
same way, from the `skills` folder under the path of the project.

**Probe:** [`probe_skill_portability.py`](probe_skill_portability.py) — read-only, prints the number of names of the repository that every skill carries.

## 1. The question

How many names of **this** repository does each skill of **this**
repository carry — and what happens to an agent that loads such a skill in
another project?

## 2. The measurement

The probe counts, for every skill, the paths in its body that name a
tracked file of the repository.  The two versions measured are the skills
of `master` and the skills of the tree.

```
the repository : agent-torvalds
the revision   : master

skill         before   after
-----------------------------
add-toolkit        8       0
develop            7       0
investigate        2       0
release            3       0
run-tests         15       0
-----------------------------
total             35       0
```

**Thirty-five names before, none after.**  The denominator is the tracked
files of the repository: 632 files, of which the skills named 35.

The names were of two kinds.  Some were the **inputs** of a procedure — the
gate script, the baseline of the suite, the files that declare the version,
the script that checks for user paths.  Some were the **layout** of this
repository — the folder of a toolkit, the file that registers the alias,
the module that hands the tools to the agent.

## 3. The root cause

A skill was written as a procedure **of this project**, and the writing
never asked the question that a procedure for a *kind* of project has to
answer: *what is the same in the next project of this kind?*

The answer is nothing that is named.  What is the same is the **order** of
the work, the **shape** of a release, the **obligations** of a toolkit —
and the way the agent finds the names is the same everywhere: it looks
where the project keeps them.

## 4. The fix

* **A skill names a convention, or a place to look.**  The gate of a
  project is not named; the skill says where to look for it — the workflow
  files, the task file, the scripts folder — and the agent reads the name
  from the project it works in.

* **The check is a script.**  `scripts/check_skill_portability.py` reads
  the tracked files of a repository and reports the skills that name one
  of them.  It is a script and not a test, so that a third-party
  repository can run it on the skills it ships:

  ```bash
  python scripts/check_skill_portability.py /path/to/other/project
  ```

* **The priority of the project.**  The agent looks for a `skills` folder
  under the path of the project it works in, at start-up, and the
  procedures it holds override the ones of the operator with the same
  name.  The option `skills.dirs` adds roots and never removes one.

## 5. Verification

* **The probe**: 35 couplings before, 0 after — the numbers above.
* **The check against the old skills**: it reports the 35 findings of the
  skills of `master`, and it exits with 1.  A gate that cannot fail is no
  gate, and the check can fail.
* **The tests**: `tests/test_project_skills.py` runs the check over
  `skills/`, and it checks that the check catches a skill that names a
  file of the repository.
* **The tests of the discovery**: `tests/test_skills.py` — the order of the
  roots, the option that adds and the one that never removes, and the
  skills of a third-party project overriding the ones of the operator.
* **The gate of the project**: `scripts/ci_test_gate.py` — the new
  failures are `0`.

## 6. What is *not* in this change, and why

* **The kinds of skill are not in the catalog.**  The skills are still
  found by name, and the catalog still lists them all.  A kind — a
  *Python* project, a project with a gate — is a useful axis, and the
  repository already detects fifteen kinds of project.  But the catalog is
  a tool result and not a prompt, so the cost of one more name in it is
  paid by the runs that ask for it, and the filtering it would bring is a
  change of the feature, not a change of these skills.  It is the next
  change, not this one.

* **The skills are not moved out of this repository.**  They belong to
  the project that carries them, and the tests that guard them belong to
  it too.

* **The facts of this repository did not disappear.**  The number of the
  known failures, the files that declare the version and the layout of a
  toolkit are still written down — in `docs/`, where they belong.  A
  skill is a procedure, and a procedure is not the place of the facts of
  one project.

## 7. The recommendation to the operator

The skills of this repository now hold for any project of their kind, and
the folder of a third-party repository is found and wins.  The cost of the
change is a check that runs over five files.

What is left to decide is the **kind** of the skills: the catalog could
name the kind of each skill, and the agent could be handed the procedures
that fit the kind of the project it stands in.  The machinery is already
there — the repository detects fifteen kinds of project — and the
measurement that would settle it is a probe over the cost of the catalog.
