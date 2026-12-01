"""
Tests for the **skills folder of a project** — the folder the project
manager creates at the start-up, and the rule that keeps it out of git.

The rule
--------
The procedures of a project live in the ``.torvalds/skills`` folder under
the root of the project, and that folder is **local**: it holds what the
operator and the agent write on this machine, and it is never published.
It is therefore kept out of git.

The folder is named after the agent, and not ``skills``: a project of its
own may carry a ``skills`` folder — a third-party repository ships
procedures of its own under that name — and the folder of the agent must
never stand in its way.

The skills that ship with the agent live under the **assets** and not
under the root of the repository — they are a part of the product, and
they are tracked.  The two are separate on purpose: the agent is
developed with itself, and the folder of the project never stands in the
way of the skills that ship with it.

The exception
-------------
A third-party repository may ship procedures of its own under its
``skills`` folder, and those are **tracked**.  The rule of git never
touches a file that is tracked, and a repository that owns the folder
keeps it: the rule is not written for it.

The older layout
----------------
The local folder of the skills used to be ``<project>/skills``.  A
project that was worked in carries the procedures of its operator in it,
and the folder is **ignored** by the repository — that is how the agent
kept it local.  The start-up moves it into the folder of the agent, and
leaves it alone when the repository owns it.

Category: Project Management
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

from project_manager import ProjectManager
from project_manager.skills_dir import (
    GITIGNORE_ENTRY,
    ensure_project_skills_dir,
    gitignore_has_entry,
    migrate_legacy_skills_dir,
    skills_are_tracked,
)


def git(path: Path, *args: str) -> None:
    """Run a git command in *path*."""
    subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        check=True,
    )


def write_skill(folder: Path, name: str) -> Path:
    """Write one skill into *folder* and return the file it was written to."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: Do the {name}.\n---\n\nthe body\n",
        encoding="utf-8",
    )
    return path


class TestTheSkillsFolderOfAProject(unittest.TestCase):
    """The folder the project manager creates at the start-up."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_the_folder_is_created_under_the_root_of_the_project(self) -> None:
        """The folder of the skills of the project is there after the start-up."""
        result = ensure_project_skills_dir(self.root)

        self.assertTrue((self.root / ".torvalds" / "skills").is_dir())
        self.assertTrue(result.created)

    def test_the_folder_is_named_after_the_agent(self) -> None:
        """The folder of the agent is not the folder of the project.

        A third-party repository may carry a ``skills`` folder of its
        own, and the agent must never take it for its own.
        """
        ensure_project_skills_dir(self.root)

        self.assertTrue((self.root / "skills").is_dir() is False)
        self.assertTrue((self.root / ".torvalds").is_dir())

    def test_the_folder_is_not_created_again(self) -> None:
        """The second start-up finds the folder, and says so."""
        ensure_project_skills_dir(self.root)

        result = ensure_project_skills_dir(self.root)

        self.assertFalse(result.created)
        self.assertTrue((self.root / ".torvalds" / "skills").is_dir())

    def test_nothing_is_created_for_a_project_that_is_not_there(self) -> None:
        """A path that is not a project holds no skills folder."""
        result = ensure_project_skills_dir(self.root / "nothing")

        self.assertFalse(result.created)
        self.assertFalse((self.root / "nothing").exists())

    def test_the_folder_is_kept_out_of_git(self) -> None:
        """The rule is written into the ``.gitignore`` of the project."""
        result = ensure_project_skills_dir(self.root)

        self.assertTrue(result.gitignore_updated)
        self.assertTrue(gitignore_has_entry(self.root))
        self.assertIn(
            GITIGNORE_ENTRY,
            (self.root / ".gitignore").read_text(encoding="utf-8"),
        )

    def test_the_rule_is_not_written_twice(self) -> None:
        """The second start-up leaves the ``.gitignore`` alone."""
        ensure_project_skills_dir(self.root)
        before = (self.root / ".gitignore").read_text(encoding="utf-8")

        result = ensure_project_skills_dir(self.root)
        after = (self.root / ".gitignore").read_text(encoding="utf-8")

        self.assertFalse(result.gitignore_updated)
        self.assertEqual(before, after)

    def test_the_rule_of_the_project_is_kept(self) -> None:
        """The ``.gitignore`` of the project keeps what it holds."""
        (self.root / ".gitignore").write_text("build/\n*.pyc\n", encoding="utf-8")

        ensure_project_skills_dir(self.root)

        text = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("build/", text)
        self.assertIn(GITIGNORE_ENTRY, text)

    def test_a_repository_that_tracks_the_folder_keeps_it(self) -> None:
        """The rule is not written for a folder the repository owns.

        A third-party repository that ships procedures of its own keeps
        them under its ``.torvalds/skills`` folder, and they are tracked.
        The rule of git does not touch a tracked file, and the repository
        keeps the folder.
        """
        git(self.root, "init")
        write_skill(self.root / ".torvalds" / "skills", "deploy")
        git(self.root, "add", ".torvalds/skills")

        result = ensure_project_skills_dir(self.root)

        self.assertTrue(result.tracked)
        self.assertFalse(result.gitignore_updated)
        self.assertFalse((self.root / ".gitignore").exists())
        self.assertTrue(skills_are_tracked(self.root))

    def test_the_message_says_what_was_done(self) -> None:
        """The operator reads one line, and it says what happened."""
        result = ensure_project_skills_dir(self.root)

        self.assertIn("skills", result.message)
        self.assertIn(".torvalds", result.message)


class TestTheFolderOfTheProject(unittest.TestCase):
    """The ``skills`` folder of a third-party repository."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_the_folder_of_the_project_is_left_alone(self) -> None:
        """The agent never writes into the folder the project owns."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        git(self.root, "add", "skills")

        result = ensure_project_skills_dir(self.root)

        self.assertTrue(result.project_owns_skills)
        self.assertTrue((self.root / "skills" / "deploy" / "SKILL.md").is_file())
        self.assertTrue((self.root / ".torvalds" / "skills").is_dir())

    def test_the_message_says_that_the_project_carries_one(self) -> None:
        """The operator is told that the two folders are apart."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        git(self.root, "add", "skills")

        result = ensure_project_skills_dir(self.root)

        self.assertIn("skills", result.message)
        self.assertIn(".torvalds", result.message)

    def test_the_rule_is_not_written_for_the_folder_of_the_project(self) -> None:
        """The rule of the agent is about the folder of the agent."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        git(self.root, "add", "skills")

        result = ensure_project_skills_dir(self.root)

        self.assertTrue(result.gitignore_updated)
        self.assertIn(GITIGNORE_ENTRY, (self.root / ".gitignore").read_text())


class TestTheOlderLayout(unittest.TestCase):
    """The folder of the older layout — ``<project>/skills``."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_the_ignored_folder_is_moved_into_the_folder_of_the_agent(self) -> None:
        """The procedures of the operator are not left behind.

        The folder of the older layout was the folder of the agent, and
        the repository ignored it: it is the folder of the agent now.
        """
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        (self.root / ".gitignore").write_text("skills/\n", encoding="utf-8")

        result = ensure_project_skills_dir(self.root)

        self.assertTrue(result.migrated)
        self.assertFalse((self.root / "skills").exists())
        self.assertTrue(
            (self.root / ".torvalds" / "skills" / "deploy" / "SKILL.md").is_file()
        )

    def test_a_folder_the_repository_owns_is_not_moved(self) -> None:
        """A tracked folder belongs to the repository, and it stays."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        git(self.root, "add", "skills")
        (self.root / ".gitignore").write_text("skills/\n", encoding="utf-8")

        result = ensure_project_skills_dir(self.root)

        self.assertFalse(result.migrated)
        self.assertTrue((self.root / "skills" / "deploy" / "SKILL.md").is_file())

    def test_a_folder_that_is_not_ignored_is_not_moved(self) -> None:
        """A folder the repository does not ignore was never ours."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")

        result = ensure_project_skills_dir(self.root)

        self.assertFalse(result.migrated)
        self.assertTrue((self.root / "skills" / "deploy" / "SKILL.md").is_file())

    def test_nothing_is_moved_when_the_folder_of_the_agent_is_there(self) -> None:
        """Two folders are never merged behind the back of the operator."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        write_skill(self.root / ".torvalds" / "skills", "release")
        (self.root / ".gitignore").write_text("skills/\n", encoding="utf-8")

        result = ensure_project_skills_dir(self.root)

        self.assertFalse(result.migrated)
        self.assertTrue((self.root / "skills" / "deploy" / "SKILL.md").is_file())
        self.assertTrue(
            (self.root / ".torvalds" / "skills" / "release" / "SKILL.md").is_file()
        )

    def test_the_migration_can_be_left_off(self) -> None:
        """The caller may ask for the folder and nothing else."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        (self.root / ".gitignore").write_text("skills/\n", encoding="utf-8")

        result = ensure_project_skills_dir(self.root, migrate_legacy=False)

        self.assertFalse(result.migrated)
        self.assertTrue((self.root / "skills" / "deploy" / "SKILL.md").is_file())

    def test_the_migration_returns_the_folder_it_moved_into(self) -> None:
        """The helper says where the procedures went."""
        git(self.root, "init")
        write_skill(self.root / "skills", "deploy")
        (self.root / ".gitignore").write_text("skills/\n", encoding="utf-8")

        moved = migrate_legacy_skills_dir(self.root)

        self.assertEqual(moved, self.root / ".torvalds" / "skills")

    def test_the_migration_does_nothing_without_a_folder(self) -> None:
        """A project without the old folder has nothing to move."""
        self.assertIsNone(migrate_legacy_skills_dir(self.root))


class TestTheProjectManager(unittest.TestCase):
    """The project manager is what creates the folder."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_the_manager_creates_the_folder(self) -> None:
        """The manager holds the folder of the skills of the project."""
        manager = ProjectManager(workspace_path=str(self.root))

        result = manager.ensure_skills_dir()

        self.assertTrue((self.root / ".torvalds" / "skills").is_dir())
        self.assertEqual(result.path, self.root / ".torvalds" / "skills")

    def test_the_manager_creates_the_folder_of_another_project(self) -> None:
        """The path of the project is an argument, and not the workspace."""
        manager = ProjectManager(workspace_path=str(self.root))
        other = self.root / "other"
        other.mkdir()

        result = manager.ensure_skills_dir(str(other))

        self.assertTrue((other / ".torvalds" / "skills").is_dir())
        self.assertEqual(result.path, other / ".torvalds" / "skills")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
