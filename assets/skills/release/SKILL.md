---
name: release
description: Prepare and publish a release of this project. Use it when the user asks to release, publish, ship or tag a version.
---

# Release

A release is **a changelog entry, a version declaration, a merge into the
base branch and a tag**.  Nothing is published from a feature branch, and
the operator pushes.

## The version is read, not chosen

The version is declared in the files of the project, in more than one
place, and a release makes every one of them true.  Find the places
before the release:

* the packaging metadata — `pyproject.toml`, `setup.cfg`, `package.json`,
  `Cargo.toml`, `go.mod`, `pom.xml`;
* a constant in the source — `__version__`, `VERSION`, `version = "..."`;
* a script that carries the version — a deployment script, a launcher.

Search for the version that is already there and follow every place that
names it:

```bash
grep -rn "<the current version>" --exclude-dir=.git .
```

Do not invent a version, and do not bump one of the declarations without
the others — a tag that names a version the code does not carry is a lie.

The links of the changelog and the page of the release are built from the
remote of the repository:

```bash
git remote -v
```

## The checklist

1. **The tests.**  The gate of the project — the new failures must be `0`.
2. **The changelog.**  In `CHANGELOG.md`, turn the unreleased heading into
   the heading of the version, with the date, and update the link block at
   the bottom of the file when it carries one — the unreleased link then
   points at the version that was just released.
3. **The version declarations.**  Every place of the list above, to the
   new version.
4. **The summary.**  The release section opens with a short paragraph that
   says what the release *is* — what changed, and the two or three things
   that matter.  The last release of the project is the model.
5. **The commit**, on a branch, reviewed through a pull request:

   The branch is created only after the operator has approved it — the
   name of the branch and the branch it starts from are named, and the
   answer is waited for.  A release branch is a branch like any other.

   ```bash
   git checkout -b release/v<version> <base-branch>
   git commit -am "docs: the changelog for v<version>"
   ```

   The changelog, the version declarations and the summary go together.
   They are one commit, because a tag that names a version the code does
   not carry is a lie.
6. **The merge.**  The operator merges the pull request into the base
   branch.
7. **The tag**, after the merge:

   ```bash
   git tag -a v<version> -m "v<version> — <one line about the release>"
   git push origin v<version>
   ```

8. **The release on the forge**, when the project has one, with the same
   text as the tag message:

   ```bash
   gh release create v<version> --title "v<version>" --notes "<the summary>"
   ```

## The rules that hold at every step

* **Never push without the operator's approval.**  The branch, the tag and
  the release are three separate pushes, and each of them needs it.
* **Never merge.**  The pull request is opened and reviewed; the operator
  merges it.
* **The changelog is the history.**  Every entry carries the reason, not
  only the change: what was wrong, what was measured, and why the fix is
  the one that was chosen.  The last release of the project is the model.
