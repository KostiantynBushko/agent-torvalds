"""
Tests for the skills **of this project** — the ones under
``assets/skills/``.

The feature is forgiving on purpose: a skill that cannot be read is
skipped, and a skill without a name is skipped, so that a broken skill
never keeps the agent from starting.  That is the right behaviour for a
skill the operator writes on the machine — but it makes a broken skill in
**the repository** invisible.  Nothing fails, nothing warns, and the
procedure is simply never loaded.

These tests are the eyes for that case.  They check the skills that ship
with the project: that they are found, that each one has a name and a
description, that the description says *when* the skill is worth loading,
and that the body fits into the limit the feature cuts it to.

They check the two rules that make a skill **travel**:

* a skill names **no file of the repository it ships in** — the procedure
  says where to look, and the agent reads the name from the project it
  works in;
* a skill names **no skill but a portable one** — the coupling between the
  skills runs from the specific to the general.

The tests of the feature itself are in ``tests/test_skills.py``.

Category: Infrastructure
"""

import re
import unittest
from pathlib import Path
from typing import List

from components.skills import (
    DEFAULT_BODY_TOKEN_LIMIT,
    SKILL_FILENAME,
    discover_skills,
    parse_frontmatter,
)
from components.tokens import count_tokens_of, get_tokenizer

#: The root of the repository, and the skills that ship with the agent
#: under it.  They live under the **assets** and not under the root of
#: the repository: the folder of the root holds the procedures of the
#: project, and that folder is kept out of git.
ROOT = Path(__file__).resolve().parent.parent
PROJECT_SKILLS = ROOT / "assets" / "skills"

#: The skills that **travel** — the ones that describe a procedure of any
#: software project, and not of a project of a kind.
#:
#: A skill may name one of these.  A skill that travels names none of the
#: others: the coupling runs from the specific to the general, and a skill
#: that names a skill of a project cannot leave that project.
#:
#: ``version-control`` is here for the same reason as ``develop``: a branch
#: and a commit are the vocabulary of every project that keeps a history,
#: and nothing in it holds for a kind of project alone.
PORTABLE_SKILLS = {"develop", "version-control"}


def project_skills() -> List:
    """Return the skills of this project, as the agent would find them."""
    return discover_skills([PROJECT_SKILLS])


class TestTheSkillsOfTheProject(unittest.TestCase):
    """The skills that ship with the repository, under ``assets/skills/``."""

    def setUp(self) -> None:
        self.skills = project_skills()

    def test_the_project_carries_skills(self) -> None:
        """The repository holds at least one skill — the feature has material."""
        self.assertTrue(
            self.skills,
            "There is no skill under assets/skills/ — the project has "
            "nothing to load, and the feature cannot be tried out.",
        )

    def test_every_skill_is_found(self) -> None:
        """Every folder under ``assets/skills/`` is found by the discovery."""
        folders = sorted(
            entry.name
            for entry in PROJECT_SKILLS.iterdir()
            if entry.is_dir()
        )
        found = sorted(skill.name for skill in self.skills)
        self.assertEqual(folders, found)

    def test_every_skill_has_a_description(self) -> None:
        """A skill without a description cannot be chosen: the catalog line is empty."""
        for skill in self.skills:
            with self.subTest(skill=skill.name):
                self.assertTrue(
                    skill.description.strip(),
                    f"The skill {skill.name} has no description — the model "
                    f"has nothing to read in the catalog.",
                )

    def test_every_description_says_when_to_use_the_skill(self) -> None:
        """The description must carry the *when*, not only the *what*.

        The catalog is the only thing the model sees before it decides, so
        a description that names the trigger is the difference between a
        skill that is loaded and a skill that is never read.
        """
        for skill in self.skills:
            with self.subTest(skill=skill.name):
                self.assertIn(
                    "use it when",
                    skill.description.lower(),
                    f"The description of {skill.name} does not say when the "
                    f"skill is worth loading.",
                )

    def test_every_body_fits_into_the_limit(self) -> None:
        """A body that is too long is cut when it is loaded — and the cut is a loss."""
        for skill in self.skills:
            with self.subTest(skill=skill.name):
                count, _estimated = count_tokens_of(skill.body)
                self.assertLessEqual(
                    count,
                    DEFAULT_BODY_TOKEN_LIMIT,
                    f"The body of {skill.name} takes {count} tokens, which is "
                    f"more than the limit of {DEFAULT_BODY_TOKEN_LIMIT} — it "
                    f"would be cut when it is loaded.",
                )

    def test_every_body_is_written_for_the_agent(self) -> None:
        """A body is a list of steps, not an essay."""
        for skill in self.skills:
            with self.subTest(skill=skill.name):
                self.assertTrue(
                    skill.body.strip(),
                    f"The skill {skill.name} has an empty body.",
                )

    def test_the_frontmatter_of_every_skill_is_parsed(self) -> None:
        """A file whose frontmatter does not parse is a body without a description."""
        for path in sorted(PROJECT_SKILLS.glob(f"*/{SKILL_FILENAME}")):
            with self.subTest(skill=path.parent.name):
                metadata, body = parse_frontmatter(path.read_text(encoding="utf-8"))
                self.assertIn("name", metadata)
                self.assertIn("description", metadata)
                self.assertTrue(body.strip())

    def test_no_skill_carries_a_user_path(self) -> None:
        """The repository is public: a skill may not carry a private path.

        The **published** form of a path — ``/home/<user>/...`` — is
        allowed; the private one is not.  The check is the checker of
        Rule 7, so the two cannot drift apart: a pattern of its own
        would reject the form the rule publishes.
        """
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "check_no_user_paths",
            ROOT / "scripts" / "check_no_user_paths.py",
        )
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)

        for skill in self.skills:
            with self.subTest(skill=skill.name):
                findings = checker.find_user_paths(skill.body)
                self.assertEqual(
                    findings,
                    [],
                    f"The skill {skill.name} carries a user path: {findings}",
                )

    def test_a_skill_names_only_a_portable_skill(self) -> None:
        """The coupling between the skills runs from the specific to the general.

        A **portable** skill describes a procedure of *any* software
        project.  Every other skill describes a procedure of a project of
        a **kind** — a project with a gate, a project with a release, a
        project that gives the agent toolkits — and it holds for every
        project of that kind.

        So a skill may name a portable one, and a portable one names
        **none** of them: a skill that points at a skill of a project
        cannot leave that project, because the procedure it points at is
        not there.

        A name of a skill is the name of its own — the path of a folder
        (``investigate/<topic>/``) is a name of the project, and not the
        name of the skill that works in it.
        """
        for skill in self.skills:
            for other in self.skills:
                if other.name == skill.name:
                    continue
                if other.name in PORTABLE_SKILLS:
                    # A portable skill is there in every project, so naming
                    # it costs this one nothing: it still travels.
                    continue
                pattern = re.compile(
                    rf"(?<![\w/]){re.escape(other.name)}(?![\w/-])"
                )
                self.assertNotRegex(
                    skill.body,
                    pattern,
                    f"The skill {skill.name} names the skill {other.name}. "
                    f"A skill may name only a portable one "
                    f"({', '.join(sorted(PORTABLE_SKILLS))}) — the coupling "
                    f"runs from the specific to the general, and not the "
                    f"other way round.",
                )

    def test_every_skill_travels(self) -> None:
        """A skill names no file of the repository it ships in.

        A procedure that names a file of one repository cannot be used in
        another one: the agent that loads it is left with a name it
        cannot resolve.  So a skill names a **convention** — a
        ``CHANGELOG.md``, a ``pyproject.toml`` — and says **where to
        look** for the rest.

        The check is a script, so that a third-party repository can run
        it on the skills it ships: ``scripts/check_skill_portability.py``.
        """
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "check_skill_portability",
            ROOT / "scripts" / "check_skill_portability.py",
        )
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)

        findings = checker.check(PROJECT_SKILLS, ROOT)
        self.assertEqual(
            [],
            [str(finding) for finding in findings],
            "A skill names a file of the repository, and does not travel.",
        )

    def test_the_portability_check_catches_a_coupling(self) -> None:
        """The check must be able to fail — a gate that cannot fail is no gate.

        A skill that names a file of the repository has to be caught, or
        the rule is a sentence in a document and not a rule.
        """
        import importlib.util
        import tempfile

        spec = importlib.util.spec_from_file_location(
            "check_skill_portability",
            ROOT / "scripts" / "check_skill_portability.py",
        )
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)

        with tempfile.TemporaryDirectory() as tmp:
            skills_root = Path(tmp) / "skills"
            folder = skills_root / "coupled"
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(
                "---\nname: coupled\ndescription: It names a file.\n---\n\n"
                "Run `scripts/ci_test_gate.py` before the commit.\n",
                encoding="utf-8",
            )

            findings = checker.check(skills_root, ROOT)

        self.assertTrue(
            findings,
            "The portability check found nothing in a skill that names a "
            "file of the repository — the check cannot fail, and it is no "
            "check at all.",
        )
        self.assertIn("ci_test_gate.py", str(findings[0]))

    def test_the_skills_are_reachable_through_the_project_root(self) -> None:
        """The default roots find the skills that ship with the agent.

        The skills live under the **assets** — they are a part of the
        product — and the default roots carry them, so that the agent
        has its procedures whatever the project it works in is.
        """
        from components.skills import default_skill_roots

        roots = default_skill_roots(ROOT)
        self.assertIn(PROJECT_SKILLS, roots)
        found = discover_skills(roots)
        names = {skill.name for skill in found}
        self.assertTrue(
            {skill.name for skill in self.skills} <= names,
            "The skills of the project are not found through the default roots.",
        )

    def test_the_catalog_of_the_project_is_small(self) -> None:
        """The catalog is a tool result, not the prompt — but it is still read."""
        from components.skills import render_catalog

        catalog = render_catalog(self.skills)
        tokenizer = get_tokenizer()
        if tokenizer is None:
            self.skipTest("No tokenizer is available — the count would be an estimate.")

        self.assertLess(
            len(tokenizer(catalog)),
            500,
            "The catalog of the skills of the project takes more than 500 "
            "tokens — the skills are described too verbosely.",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
