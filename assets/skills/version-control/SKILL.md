---
name: version-control
description: Branch, name, commit and keep a repository clean, following the conventions of git version control. Use it when the user asks which branch a change belongs on, how to name one, how to write a commit, or what may never be committed.
---

# Version control

The history of a repository is read, not just written: **the branch a change
lives on says what kind of change it is**, and the commit says what it did
and why.  This skill is the convention for both.

Where the project keeps a file of its own conventions and that file differs,
the project wins — it is read first, and this skill is the default for the
project that has none.

## 1. The permanent branches

Two branches are permanent, and **neither receives a commit of its own**.

* `main`, or `master` where the project says so — the most stable code,
  ready to ship at every commit.  A change reaches it through the merge of
  a `release/` or `hotfix/` branch, and the merge is followed by a **tag**
  that names the version.  Direct commits are prohibited, and where the
  repository can enforce it, they are prohibited at the repository level.
* `develop` — the integration branch.  `feature/` and `bugfix/` branches
  merge into it, so it moves between states of readiness and is not always
  whole.  Direct commits are prohibited here too.

**`develop` never merges into `main`.**  What crosses is a `release/` branch,
and the tag on `main` is what marks the crossing.

*The project with one permanent branch.*  A project that keeps no
`develop` has nowhere else to integrate: its `feature/` and `bugfix/`
branches go to `main` by pull request, and the tag is still what marks a
version.  What does not change is the prohibition — the branch is reached
by a reviewed merge, never by a commit.

## 2. The prefixes

The prefix is the kind of work, and the rest of the name says the work
itself, in the words of the request.  A ticket number goes in front of the
description when the project issues one.

| prefix | what it is | departs from | returns to |
|---|---|---|---|
| `feature/<short-description>` | new functionality | `develop` | `develop` |
| `bugfix/<ticket-number>-<short-description>` | an error in the code under development, or in a `release/` branch | the branch that carries the buggy code | the branch it departed |
| `release/<version>` | preparing a version to ship | `develop` | `main` **and** `develop` |
| `hotfix/<short-description>` | a serious error in the product | `main` | `main`, `develop`, and every active branch |
| `support/<version>` | long-term support of a released version | the tag of that version | itself |

**`release/`.**  On this branch, and only here: the critical errors that
must be fixed before shipping, the documentation and the materials of the
version, the resources it needs — build and packaging scripts, a prepared
database — and the test run that says it meets its requirements.  A
critical error found while the branch is tested is fixed here.  When it is
ready, it is merged into `main` and into `develop`, tagged, and deleted.

**`hotfix/`.**  For what cannot wait for the next version.  It departs from
`main`, fixes the error, and is merged into `main`, into `develop` and into
every active branch, so that the next version does not reintroduce it.
Then it is tagged and deleted.

**`support/`.**  Only critical errors and vulnerabilities, never a new
feature: the point is that a user who cannot or will not upgrade still runs
something safe.  A `support/` branch is a version of the product in its own
right, and the whole flow above runs inside it — its features, its `release/`
branches, its hotfixes.

**`bugfix/`.**  The branch it departs from is the evidence in the report:
a defect of the development version departs from `develop`, a defect found in a
`release/` branch departs from it, and a defect of production
is a `hotfix/`, not a `bugfix/`.

## 3. Before the branch exists

1. **The base is the latest state of the branch it departs.**  Fetch first,
   fast-forward or merge, and only then create the branch.  A branch cut
   from a stale base is a conflict later, and a conflict is the expensive
   part of a review.
2. **One branch, one change** — small enough that its pull request is read
   in one sitting.
3. **The target of the pull request is the branch the work departs from.**
   That is what makes the merge in step 2 of the table above automatic.
4. **The merge is the operator's.**  The branch and its pull request are the
   agent's work; the merge into a permanent branch belongs to the person who
   owns the repository.

## 4. The commit

Seven rules, in order:

1. **A blank line separates the subject from the body.**
2. **The subject is at most 50 characters.**
3. **The subject is capitalised.**
4. **The subject carries no period at its end.**
5. **The subject is in the imperative mood** — *Add*, not *Added*, not
   *Adds*: the subject says what the commit does.
6. **Body lines are at most 72 characters**, wrapped at the word.
7. **The body says what changed and why** — the reason, the measurement, the
   alternative that was not taken.  The diff already says *how*.

A commit is one change.  A subject that needs the word *and* twice is two
commits.

## 5. What is never committed

1. **Keys and certificates.**  A confidential key committed is a key
   published, and the history keeps it after the file is deleted.
2. **The personal data of a user, in any form** — a local configuration, a
   path, a host name, the name of a local account, a database export.  Where
   a document needs one, it writes the generic form.
3. **Environment configuration** that carries confidential parameters or
   the settings of one machine.
4. **Development and virtual environment configuration** — the environment
   is created by the dependency manager, not carried in the repository.
5. **Binary files**, except where the project genuinely needs them: a
   graphic asset is the example, an archive of the code is not.
6. **Files and folders of third-party libraries.**  The dependency manager
   owns them, and a copy in the repository is a copy nobody upgrades.

**`.gitignore` is the mechanism**, and it is written before the first commit
rather than after the finding.  A file that turns up in `git status` as
untracked is read before it is added: the default answer is no.

## 6. The two procedures, end to end

**A feature, or a supplement to an existing one.**

1. `feature/<ticket-number>-<short-description>`, from a fresh `develop`.
2. Commit the change, and keep the pull request small as it grows.
3. Cover it with the tests the project specifies, for the acceptance
   criteria of the feature and for compliance with them.
4. Check it by hand: the feature does what the request says, and nothing
   else in the project changed.
5. Pull request against `develop`.  Merged after the approval, and the
   branch deleted with it.

**A defect.**

1. Take the version from the report, and with it the branch the fix departs
   from: `develop` for the development version, the `release/` branch for a version
   being shipped, and `hotfix/` from `main` for production.
2. Fetch the branch, then `bugfix/<ticket-number>-<short-description>`.
3. Commit the fix with the test that proves it, and the regression test the
   project needs.
4. Verify that the defect is gone **and** that nothing else broke — the
   regression suite is what answers the second half.
5. Pull request against the branch it departed.  Merged after the approval,
   and the branch deleted with it.

## 7. The branch that is finished

**A branch whose pull request was merged into `develop` — or into the branch
it departed — is finished, and it is deleted after the merge, on `origin` and
locally.**  The merge is the pull request's act, and the deletion belongs to
it: *Delete branch* on the merged pull request removes the remote ref (a
repository setting can do it unpressed); from a terminal, the merge is
`gh pr merge <number> --delete-branch`.  The deletion costs a ref; the
commits are in the branch the pull request merged into.  It needs no approval
beyond the merge, and a branch that stays is a history read as if the work
were still open.

**Verify the merge first — how it was made decides how.**  A true merge or a
fast-forward leaves the commits as ancestors, so `git branch --merged
develop` lists the branch and `git branch -d` accepts it.  A **squash or a
rebase merge, the default of a pull request, does not**, and both then call
the branch unmerged: that is not evidence of unfinished work.  The evidence
is the content:

```sh
git diff --name-status develop <branch>   # empty: all of it is in develop
```

An empty diff is the proof, and `-D` then forces nothing the diff has not
established.  Record `git rev-parse <branch>` before the deletion — it is
the only handle a recovery needs — then delete both refs:
`git branch -d <branch>`, and `git push origin --delete <branch>` for the
remote one.

**Asked about first:** a branch whose diff is not empty — including one whose
pull request was closed without a merge, which finishes nothing — a `backup/`
branch, and the permanent branches, which are never deleted.

## The rules that hold at every change

* **No commit goes directly onto `main`, `master` or `develop`.**  The
  permanent branches are reached by a reviewed merge.
* **A merge into the permanent branch is tagged, and the branch of a merged
  pull request is deleted with that merge** — a merged branch that stays is a
  history read as if the work were still open.  Section 7 says how the merge
  is verified first.
* **The merge is the operator's**, at every level.
* **A destructive operation is confirmed first** — a force-push, a rebase, a
  reset, and a deletion that section 7 does not cover.
* **Nothing from the list of section 5 is committed**, and the check is made
  on the staged content before the commit, not after the push.
