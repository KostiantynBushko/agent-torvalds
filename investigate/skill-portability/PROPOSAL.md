# Proposal — the skills of the project travel

## The question

The operator asked, on 2026-11-30, that the skills of this project be made
**less coupled** and **less related to the agent-torvalds project**, and
that the agent look for a `skills` folder **under the path of the project**
at start-up and use it with priority — because a skill may be loaded from a
**third-party** repository.

## What is proposed

1. **The rule.**  A skill names **no file of the repository it ships in**.
   What it names is a convention — a name that a kind of project may use —
   or a place to look, and the agent reads the name from the project it
   works in.

2. **The check.**  `scripts/check_skill_portability.py` — a script, so that
   a third-party repository can run it on the skills it ships.  It reads the
   tracked files of the repository and reports every skill that names one
   of them.

3. **The measurement.**  `probe_skill_portability.py` counts the couplings
   of every skill, before and after, so that the claim of the change is a
   number and not a sentence.

4. **The priority.**  The `skills` folder under the path of the project is
   looked for at start-up and wins over the skills of the operator.  The
   option `skills.dirs` adds roots and never removes one.

## Why

A skill is a procedure, and a procedure is only useful where the things it
speaks of exist.  The skills of this repository named the gate script, the
baseline of the suite, the files that declare the version and the layout of
a toolkit — thirty-five names that do not exist in the next project.  An
agent that loaded such a skill there was left with a name it could not
resolve.

The rule that fixes it is also the rule that makes the skills of a
third-party repository work: a procedure that names no file of a project
holds for every project of its kind.
