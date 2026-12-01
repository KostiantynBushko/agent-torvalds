---
name: develop
description: Carry a change through a software project, from the request to the pull request. Use it when the user asks for a feature, a fix, or any other change to the code.
---

# Develop

A change is **a branch, a diff, a green gate and a pull request**.  The
operator merges it.  The agent never merges, and never commits or pushes
without the approval for that action.

This skill is the **order** of the work, for any software project.  The
procedures that cover the parts of the work live in skills of their own,
and each one is loaded when the task calls for it: `list_skills` names what
is there, and `activate_skill` loads the one that fits.  Nothing is
repeated here.

**This skill names no other skill, and no file of any project.**  The
coupling between the skills runs from the specific to the general: a
procedure that belongs to a project may name one that travels, and a
procedure that travels names none of them.  A skill that names a skill of
a project cannot leave that project — it points the agent at a procedure
the next project does not have.

The same holds for the **files**: where a step names a file or a command,
the name is the convention of a kind of project, not the layout of one
repository.  A file that belongs to a single project — a gate script, a
baseline, a manifest, a deployment script — is never written down here.
The step says **where to look**, and the agent reads the name from the
project it works in.

## 1. Read the contract

The rules of a change are the rules the project carries: the file it keeps
them in — `AGENTS.md`, `CONTRIBUTING.md`, `CLAUDE.md`, or a file whose
name carries *rules*, *policy* or *conventions* — and the rules of the
repository the work happens in.  They are read at the start of every
session that touches the code.

A project that carries no such file has no contract to read, and the steps
below are the whole procedure.  The contract is the persistence mechanism,
and this skill does not repeat it.

## 2. Understand the thing before changing it

The cause of a defect is not known until it is measured.  When the request
is that something is broken, slow or wrong, load the skill whose
description says it covers the investigation, and follow it: a
**read-only** probe, and a report that carries the evidence.

A feature that has not been measured does not need a probe, but it needs
the shape of the thing written down before the code is written.

## 3. Branch

**Ask first.**  The branch is created only after the operator has approved
it: the name of the branch and the branch it starts from are put to the
operator, and the agent waits for the answer.  The agent does not create a
branch on its own, and it does not create one "to keep the tree clean" — an
unapproved branch is not a way around the approval of the commit.

```bash
git checkout -b feature/<name> <base-branch>
```

The name says what the change is, in the words of the request.  The branch
is what makes the work reviewable — the operator's tree is not the place
where the work happens.

## 4. Implement the smallest change that answers the request

* The change does what was asked, and nothing else.
* A path in the source is **computed**, never written down.
* A test that proves the fix — and it fails without it.

## 5. The gate

The **gate** of the project is the run that decides whether the change may
proceed: the command the project runs in its CI, the script it keeps for
that purpose, or the target of its task runner.  Find it before the run —
the workflow files, the task file, the scripts folder — and use it.

The line of the gate that counts the **new** failures decides, and it must
be `0`.  A suite that carries known failures is a normal state of a
project: the baseline of the project says which ones are known, and the
gate is what compares.  The count of known failures is not a regression,
and the skill that covers the suite carries the run and the baseline.

## 6. The changelog

The changelog the project keeps (`CHANGELOG.md`), under its unreleased
heading, in the section that fits: **what changed and why** — what was
wrong, what was measured, and why this fix and not another.  The entry
links the folder of the investigation when there is one.

## 7. The documentation

A change that changes what the project *does* changes what the project
*says*.  The documentation and the README follow the code.  A procedure
that is too long for the prompt belongs in a skill of its own.

## 8. Show the diff, and ask

```bash
git status
git diff
```

The operator sees the diff and a summary of the changes **before** anything
is committed.  The commit message says what changed and why.

## 9. Push, and open the pull request

Before every push: the staged content, the commit message and the body of
the pull request are searched for the **user paths** of the machine — the
home, the account, the working copy — and what was found is reported.  A
finding is fixed, not explained away.

The search is the script of the project when it has one, and a read of the
diff when it has not.  The published form of a path is always the generic
one: `~`, `/home/<user>`, `operator@example.com`.

The pull request carries the reason, the evidence, and what is **not** in
the change and why.

## The rules that hold at every step

* **Never create a branch without the approval for that action.**  The
  approval is per branch, not per session — the name of the branch and
  the branch it starts from are named, and the answer is waited for.
* **Never commit, push, tag or merge without the approval for that
  action.**  The approval is per action, not per session.
* **Never merge.**  The pull request is opened and reviewed; the operator
  merges it.
* **Destructive operations are confirmed first** — `rm`, a deleted branch,
  a force-push, a rebase, a reset.
* **The private folder of the operator is never published** — not in the
  source, not in the documentation, not in a commit message, not in the
  body of a pull request.
* **No user path of the machine is ever published** — the home, the name
  of the account, the working copy, the private folders of the disk: not
  in the source, not in the documentation, not in a commit message, not in
  the body of a pull request, not in an issue, not in a comment, not in
  the answer the agent gives to the operator.  The published form is the
  generic one: `~`, `/home/<user>`, `operator@example.com`.
* **A question asked of the operator follows the timeout** — `-1` means
  stop and wait; a finite timeout means wait, and when it expires the
  agent acts on its own judgement and says so.

## What the operator is told

At every step: what changed, what was measured, what was deliberately left
out and why, and what needs the approval.
