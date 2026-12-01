"""
Tests for the skills — the procedures the agent loads on demand.

The bug this guards against is not a crash but a **cost**: the design that
was rejected put the catalog of the skills in the system prompt, where it
is paid on every request and grows with every skill.  On the window of
the operator's model (8192 tokens) a catalog of twenty skills took 908
tokens — 16.5% of the prompt budget — for a feature that most requests
never touch.

The tests therefore check the invariant that matters: **the fixed cost of
the feature does not grow with the number of skills**, and the catalog is
not in the prompt.

The measurement is in ``investigate/agent-skills/``.

Category: Infrastructure
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import List
from unittest import mock

from components.skills import (
    DEFAULT_BODY_TOKEN_LIMIT,
    TRUNCATION_MARKER,
    Skill,
    agent_skills_root,
    cap_body,
    default_skill_roots,
    discover_skills,
    find_skill,
    find_skill_in_roots,
    install_skill,
    parse_frontmatter,
    parse_skill_dirs,
    render_catalog,
    render_prompt_section,
    root_scope,
    skill_roots,
    truncate_to_tokens,
)
from components.skills_tools import build_skills, get_skill_tools


# ---------------------------------------------------------------------------
# The helpers
# ---------------------------------------------------------------------------


def write_skill(root: Path, name: str, description: str, body: str = "the body") -> Path:
    """Write one skill into *root* and return the file it was written to."""
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "SKILL.md"
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def hide_assets(case, root: Path) -> Path:
    """Point the assets of the agent at an empty folder.

    The skills that ship with the agent are in the default roots, and a
    test that counts the skills it wrote would count **those** as well.
    The assets are hidden here, so that the test counts what it wrote.

    Args:
        case: The test case — the patch is undone when it ends.
        root: The folder of the test.

    Returns:
        The empty folder that stands for the assets.
    """
    empty = root / "no-assets"
    empty.mkdir(parents=True, exist_ok=True)
    patcher = mock.patch(
        "components.skills.agent_skills_root", return_value=empty
    )
    patcher.start()
    case.addCleanup(patcher.stop)
    return empty


def make_skills(root: Path, count: int) -> None:
    """Write *count* skills into *root*."""
    for index in range(count):
        write_skill(
            root,
            f"skill-{index}",
            f"Does the thing that the skill does, and describes when the "
            f"agent should use it. Keyword {index}.",
        )


def real_tokenizer():
    """Return the tokenizer of the agent, or ``None`` when there is none."""
    from components.tokens import get_tokenizer

    return get_tokenizer()


def schema_tokens(tools) -> int:
    """Return the number of tokens the schemas of *tools* take up."""
    from components.context_metrics import tool_schema_text

    tokenizer = real_tokenizer()
    if tokenizer is None:
        return 0
    return len(tokenizer(tool_schema_text(tools)))


# ---------------------------------------------------------------------------
# The frontmatter
# ---------------------------------------------------------------------------


class TestTheFrontmatter(unittest.TestCase):
    """The block of ``key: value`` lines at the top of a skill file."""

    def test_the_metadata_and_the_body_are_split(self):
        metadata, body = parse_frontmatter(
            "---\nname: deploy\ndescription: Deploy it.\n---\n\n# Deploy\n\nStep one.\n"
        )
        self.assertEqual(metadata["name"], "deploy")
        self.assertEqual(metadata["description"], "Deploy it.")
        self.assertNotIn("---", body)
        self.assertIn("# Deploy", body)

    def test_a_file_without_frontmatter_is_all_body(self):
        metadata, body = parse_frontmatter("# Deploy\n\nStep one.\n")
        self.assertEqual(metadata, {})
        self.assertEqual(body, "# Deploy\n\nStep one.\n")

    def test_a_quoted_value_is_unquoted(self):
        metadata, _ = parse_frontmatter(
            '---\nname: "deploy"\ndescription: \'Deploy it.\'\n---\nbody\n'
        )
        self.assertEqual(metadata["name"], "deploy")
        self.assertEqual(metadata["description"], "Deploy it.")

    def test_a_folded_description_is_joined(self):
        metadata, _ = parse_frontmatter(
            "---\nname: deploy\ndescription: The first line\n"
            "  and the second one.\n---\nbody\n"
        )
        self.assertEqual(
            metadata["description"], "The first line and the second one."
        )


# ---------------------------------------------------------------------------
# The discovery
# ---------------------------------------------------------------------------


class TestTheDiscovery(unittest.TestCase):
    """Where the skills are looked for."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_a_skill_is_found(self):
        write_skill(self.root, "deploy", "Deploy it.")
        skills = discover_skills([self.root])
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0].name, "deploy")
        self.assertEqual(skills[0].description, "Deploy it.")
        self.assertIn("the body", skills[0].body)

    def test_a_root_that_is_not_there_is_not_an_error(self):
        self.assertEqual(discover_skills([self.root / "nothing"]), [])

    def test_the_later_root_wins(self):
        user = self.root / "user"
        project = self.root / "project"
        user.mkdir()
        project.mkdir()
        write_skill(user, "deploy", "The one of the operator.")
        write_skill(project, "deploy", "The one of the project.")
        skills = discover_skills([user, project])
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0].description, "The one of the project.")

    def test_a_skill_without_a_file_is_skipped(self):
        (self.root / "empty").mkdir()
        skills = discover_skills([self.root])
        self.assertEqual(skills, [])

    def test_the_name_of_the_directory_is_used_when_the_frontmatter_has_none(self):
        folder = self.root / "deploy"
        folder.mkdir()
        (folder / "SKILL.md").write_text("no frontmatter here\n", encoding="utf-8")
        skills = discover_skills([self.root])
        self.assertEqual(skills[0].name, "deploy")

    def test_the_default_roots_are_the_assets_the_operator_and_the_project(self):
        """The roots of the default are the four that are always read.

        The **assets** come first: they are the skills that ship with
        the agent.  The skills of the operator come next, the folder the
        **project** owns comes after them, and the **local** folder of
        the agent comes last.
        """
        roots = default_skill_roots(project_root=self.root)
        self.assertEqual(len(roots), 4)
        self.assertEqual(roots[0], agent_skills_root())
        self.assertTrue(str(roots[1]).endswith("torvalds/skills"))
        self.assertEqual(roots[2], self.root / "skills")
        self.assertEqual(roots[3], self.root / ".torvalds" / "skills")

    def test_the_folder_of_the_agent_is_named_after_the_agent(self):
        """The local folder of the project is not named ``skills``.

        A third-party repository may carry a ``skills`` folder of its
        own, and the folder of the agent must never take it for its own.
        """
        local = default_skill_roots(project_root=self.root)[-1]

        self.assertEqual(local.parent.name, ".torvalds")
        self.assertEqual(local.name, "skills")
        self.assertNotEqual(local, self.root / "skills")

    def test_the_assets_of_the_agent_are_found_through_the_file(self):
        """The assets are a part of the product, and they travel with it.

        They are found through the directory of the file that reads
        them — and not through the working directory, and not through
        the path of the project.
        """
        root = agent_skills_root()
        self.assertEqual(root.name, "skills")
        self.assertEqual(root.parent.name, "assets")
        self.assertTrue(root.is_dir(), "The agent ships no skills at all.")

    def test_the_roots_carry_the_priority(self):
        """The order of the roots is the priority: the project comes last.

        The project is the more specific context — the procedure of the
        project the agent works in is the one that describes it — so it
        wins over the skills of the operator, over the packs that come
        from elsewhere, and over the skills that ship with the agent.
        """
        roots = skill_roots(project_root=self.root)
        self.assertEqual(roots[0], agent_skills_root())
        self.assertTrue(str(roots[1]).endswith("torvalds/skills"))
        self.assertEqual(roots[-2], self.root / "skills")
        self.assertEqual(roots[-1], self.root / ".torvalds" / "skills")

    def test_the_setting_adds_a_root_and_keeps_the_operator_one(self):
        """The setting adds roots; it never removes the skills of the operator."""
        pack = self.root / "pack"
        roots = skill_roots(project_root=self.root, dirs=str(pack))
        self.assertTrue(str(roots[1]).endswith("torvalds/skills"))
        self.assertIn(pack, roots)

    def test_the_skills_of_the_operator_win_over_the_ones_of_the_assets(self):
        """The operator is more specific than the vendor that ships the agent.

        The skills that ship with the agent are the ones every project
        has; the ones of the operator are the ones **this** operator
        wrote, and they win.
        """
        operator = self.root / "operator"
        operator.mkdir()
        write_skill(operator, "develop", "The one of the operator.")

        skills = discover_skills([agent_skills_root(), operator])

        develop = [skill for skill in skills if skill.name == "develop"]
        self.assertTrue(develop, "The assets carry no 'develop' skill.")
        self.assertEqual(develop[0].description, "The one of the operator.")

    def test_the_project_is_the_last_root_whatever_the_setting_says(self):
        """The folders of the project are looked for at start-up, always.

        This is the rule that lets a **third-party** repository bring its
        own skills: the agent looks for the ``skills`` folder under the
        path of the project, and it wins.  The local folder of the agent
        comes after it, and wins in turn.
        """
        pack = self.root / "pack"
        roots = skill_roots(project_root=self.root, dirs=str(pack))
        self.assertEqual(roots[-2], self.root / "skills")
        self.assertEqual(roots[-1], self.root / ".torvalds" / "skills")

    def test_the_skills_of_a_project_win_over_the_operator(self):
        """A third-party repository overrides the skills of the operator."""
        operator = self.root / "operator"
        project = self.root / "third-party" / "skills"
        operator.mkdir(parents=True)
        project.mkdir(parents=True)
        write_skill(operator, "deploy", "The one of the operator.")
        write_skill(project, "deploy", "The one of the third party.")

        hide_assets(self, self.root)

        roots = skill_roots(project_root=self.root / "third-party", dirs=str(operator))
        skills = discover_skills(roots)

        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0].description, "The one of the third party.")

    def test_the_local_folder_of_the_agent_wins_over_the_project(self):
        """The copy of the agent is the one that is loaded.

        A third-party repository carries a ``skills`` folder of its own,
        and the agent keeps its folder under a name of its own: the two
        never stand in each other's way, and the local one wins.
        """
        project = self.root / "third-party"
        own = project / "skills"
        local = project / ".torvalds" / "skills"
        own.mkdir(parents=True)
        local.mkdir(parents=True)
        write_skill(own, "deploy", "The one of the third party.")
        write_skill(local, "deploy", "The one of the agent.")

        hide_assets(self, self.root)

        skills = discover_skills(skill_roots(project_root=project))

        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0].description, "The one of the agent.")

    def test_the_two_folders_of_a_project_are_both_read(self):
        """Neither of the two folders hides the other.

        The folder of the project holds the procedures it ships, and the
        local folder of the agent holds the procedures of the machine.
        """
        project = self.root / "third-party"
        own = project / "skills"
        local = project / ".torvalds" / "skills"
        own.mkdir(parents=True)
        local.mkdir(parents=True)
        write_skill(own, "deploy", "The one of the third party.")
        write_skill(local, "release", "The one of the agent.")

        hide_assets(self, self.root)

        skills = discover_skills(skill_roots(project_root=project))

        self.assertEqual({skill.name for skill in skills}, {"deploy", "release"})

    def test_the_dirs_setting_is_split_on_the_separator(self):
        roots = parse_skill_dirs("/one:/two")
        self.assertEqual([str(root) for root in roots], ["/one", "/two"])

    def test_an_empty_dirs_setting_means_the_defaults(self):
        self.assertEqual(parse_skill_dirs(""), [])
        self.assertEqual(parse_skill_dirs(None), [])

    def test_the_scope_of_a_root_is_its_label(self):
        # The assets of the agent are the ones under the assets folder;
        # the roots of the operator are under the configuration directory
        # of the home folder; every other root belongs to a project.
        roots = default_skill_roots(project_root=self.root)
        self.assertEqual(root_scope(roots[0]), "agent")
        self.assertEqual(root_scope(roots[1]), "user")
        self.assertEqual(root_scope(roots[2]), "project")
        self.assertEqual(root_scope(roots[3]), "project")
        self.assertEqual(root_scope(self.root), "project")

    def test_the_finder_looks_outside_the_root_that_is_excluded(self):
        """The source of a copy is looked for outside the project.

        The copy that is written into the project wins over the one it
        was copied from — so the source of a copy is the one that is
        **not** in the project.
        """
        assets = self.root / "assets"
        project = self.root / "skills"
        assets.mkdir()
        project.mkdir()
        write_skill(assets, "deploy", "The one of the assets.")
        write_skill(project, "deploy", "The one of the project.")

        found = find_skill_in_roots([assets, project], "deploy", exclude=project)

        self.assertIsNotNone(found)
        self.assertEqual(found.description, "The one of the assets.")

    def test_the_finder_returns_nothing_when_every_root_is_excluded(self):
        """A skill that is only in the excluded root is not found."""
        project = self.root / "skills"
        project.mkdir()
        write_skill(project, "deploy", "The one of the project.")

        found = find_skill_in_roots([project], "deploy", exclude=project)

        self.assertIsNone(found)

    def test_the_lookup_ignores_the_case_and_the_space(self):
        skills = [Skill("deploy", "d", self.root, "b")]
        self.assertIsNotNone(find_skill(skills, " Deploy "))
        self.assertIsNone(find_skill(skills, "other"))


# ---------------------------------------------------------------------------
# The installation
# ---------------------------------------------------------------------------


class TestTheInstallation(unittest.TestCase):
    """The copy of a skill into the skills folder of a project."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

        self.assets = self.root / "assets"
        self.project = self.root / "project"
        self.project.mkdir()
        self.source = write_skill(self.assets, "deploy", "Deploy it.")

    def test_the_skill_is_copied_into_the_project(self):
        """The copy lands in the ``.torvalds/skills`` folder of the project."""
        skill = Skill("deploy", "Deploy it.", self.source, "the body")

        result = install_skill(skill, project_root=self.project)

        self.assertTrue(result.installed)
        self.assertEqual(
            result.path, self.project / ".torvalds" / "skills" / "deploy"
        )
        self.assertTrue(
            (self.project / ".torvalds" / "skills" / "deploy" / "SKILL.md").is_file()
        )

    def test_the_copy_does_not_touch_the_folder_of_the_project(self):
        """The folder the project owns is never written into.

        A third-party repository carries a ``skills`` folder of its own,
        and the agent does not write into it: the procedures it ships
        stay where they are.
        """
        own = self.project / "skills"
        own.mkdir()
        write_skill(own, "other", "The one of the project.")

        skill = Skill("deploy", "Deploy it.", self.source, "the body")
        install_skill(skill, project_root=self.project)

        self.assertEqual(
            sorted(p.name for p in own.iterdir()), ["other"]
        )

    def test_the_copy_is_refused_when_there_is_no_project(self):
        """There is nowhere to copy a skill to."""
        skill = Skill("deploy", "Deploy it.", self.source, "the body")

        result = install_skill(skill, project_root=None)

        self.assertFalse(result.installed)
        self.assertIn("no project", result.message)

    def test_the_copy_is_refused_when_the_skill_is_already_there(self):
        """A copy that replaces a copy is a decision, and it is not taken."""
        skill = Skill("deploy", "Deploy it.", self.source, "the body")
        install_skill(skill, project_root=self.project)
        (self.project / ".torvalds" / "skills" / "deploy" / "SKILL.md").write_text(
            "changed", encoding="utf-8"
        )

        result = install_skill(skill, project_root=self.project)

        self.assertFalse(result.installed)
        self.assertIn("already in the project", result.message)
        self.assertEqual(
            (
                self.project / ".torvalds" / "skills" / "deploy" / "SKILL.md"
            ).read_text(encoding="utf-8"),
            "changed",
        )

    def test_the_copy_replaces_the_skill_when_it_is_asked_for(self):
        """The copy that replaces a copy is asked for by name."""
        skill = Skill("deploy", "Deploy it.", self.source, "the body")
        install_skill(skill, project_root=self.project)
        (self.project / ".torvalds" / "skills" / "deploy" / "SKILL.md").write_text(
            "changed", encoding="utf-8"
        )

        result = install_skill(skill, project_root=self.project, overwrite=True)

        self.assertTrue(result.installed)
        self.assertNotEqual(
            (
                self.project / ".torvalds" / "skills" / "deploy" / "SKILL.md"
            ).read_text(encoding="utf-8"),
            "changed",
        )

    def test_the_whole_folder_is_copied(self):
        """A procedure may carry files of its own, and they are copied too."""
        (self.source.parent / "reference.md").write_text(
            "the reference", encoding="utf-8"
        )
        skill = Skill("deploy", "Deploy it.", self.source, "the body")

        install_skill(skill, project_root=self.project)

        self.assertTrue(
            (self.project / ".torvalds" / "skills" / "deploy" / "reference.md").is_file()
        )


class TestTheInstallationTool(unittest.TestCase):
    """The tool the model calls to copy a skill into the project."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

        self.assets = self.root / "assets"
        self.project = self.root / "project"
        self.project.mkdir()
        write_skill(self.assets, "deploy", "Deploy it.")

        self.tools = get_skill_tools(
            roots=[self.assets, self.project / ".torvalds" / "skills"],
            project_root=self.project,
        )
        self.by_name = {tool.metadata.name: tool for tool in self.tools}

    def test_the_tool_copies_the_skill_into_the_project(self):
        """The copy is written into the local skills folder of the project."""
        message = self.by_name["install_skill"].fn(name="deploy")

        self.assertIn("deploy", message)
        self.assertTrue(
            (self.project / ".torvalds" / "skills" / "deploy" / "SKILL.md").is_file()
        )

    def test_the_copy_is_in_the_catalog_right_away(self):
        """The model does not wait for the next start to use the copy."""
        self.by_name["install_skill"].fn(name="deploy")

        catalog = self.by_name["list_skills"].fn()

        self.assertIn("deploy", catalog)

    def test_the_copy_of_the_project_wins(self):
        """The project is read after the assets, and the copy is the one.

        The skills are read at the start-up, and the folder of the
        project comes after the assets: a procedure that is in the
        project is the one that is loaded.
        """
        write_skill(
            self.project / ".torvalds" / "skills", "deploy", "The one of the project."
        )

        # The tools are built again: the skills are read at the start-up,
        # and the folder of the project is read after the assets.
        tools = get_skill_tools(
            roots=[self.assets, self.project / ".torvalds" / "skills"],
            project_root=self.project,
        )
        by_name = {tool.metadata.name: tool for tool in tools}

        catalog = by_name["list_skills"].fn()
        body = by_name["activate_skill"].fn(name="deploy")

        self.assertIn("The one of the project.", catalog)
        self.assertNotIn("Deploy it.", catalog)
        self.assertIn(".torvalds/skills/deploy/SKILL.md", body)

    def test_the_tool_says_when_there_is_no_such_skill(self):
        """A name that is not a skill is not a copy."""
        message = self.by_name["install_skill"].fn(name="nope")

        self.assertIn("no skill called", message)

    def test_the_tool_is_not_added_without_a_project(self):
        """There is nowhere to copy a skill to, and the tool is not there."""
        tools = get_skill_tools(roots=[self.assets])

        self.assertNotIn("install_skill", {tool.metadata.name for tool in tools})


# ---------------------------------------------------------------------------
# The catalog
# ---------------------------------------------------------------------------


class TestTheCatalog(unittest.TestCase):
    """The text the model sees when it asks for the catalog."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        make_skills(self.root, 3)
        self.skills = discover_skills([self.root])

    def test_every_skill_is_one_line(self):
        catalog = render_catalog(self.skills)
        self.assertEqual(len(catalog.splitlines()), 3)
        self.assertIn("- skill-0:", catalog)

    def test_the_limit_is_respected(self):
        catalog = render_catalog(self.skills, limit=2)
        self.assertEqual(len(catalog.splitlines()), 3)  # two skills and the count
        self.assertIn("and 1 more", catalog)

    def test_an_empty_catalog_says_so(self):
        self.assertIn("no skills", render_catalog([]))


# ---------------------------------------------------------------------------
# The prompt
# ---------------------------------------------------------------------------


class TestThePromptSection(unittest.TestCase):
    """The whole of the tier 1 — the text the skills add to the prompt."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_nothing_is_added_when_there_is_no_skill(self):
        self.assertEqual(render_prompt_section([]), "")

    def test_the_section_names_the_tools(self):
        make_skills(self.root, 2)
        skills = discover_skills([self.root])
        section = render_prompt_section(skills)
        self.assertIn("list_skills", section)
        self.assertIn("activate_skill", section)

    def test_the_catalog_is_not_in_the_section_by_default(self):
        make_skills(self.root, 2)
        skills = discover_skills([self.root])
        section = render_prompt_section(skills)
        self.assertNotIn("skill-0", section)

    def test_the_catalog_is_in_the_section_when_it_is_asked_for(self):
        make_skills(self.root, 2)
        skills = discover_skills([self.root])
        section = render_prompt_section(skills, catalog_in_prompt=True)
        self.assertIn("skill-0", section)


# ---------------------------------------------------------------------------
# The body
# ---------------------------------------------------------------------------


class TestTheBody(unittest.TestCase):
    """The body of a skill is cut, and the cut is marked."""

    def test_a_short_body_is_untouched(self):
        body = "a short body"
        self.assertEqual(cap_body(body, limit=100), body)

    def test_a_long_body_is_cut(self):
        body = "word " * 1000
        cut = cap_body(body, limit=100)
        self.assertLess(len(cut), len(body))
        self.assertIn(TRUNCATION_MARKER, cut)

    def test_the_cut_keeps_the_tokens_under_the_limit(self):
        tokenizer = real_tokenizer()
        if tokenizer is None:
            self.skipTest("no tokenizer is available")
        body = "word " * 5000
        cut = cap_body(body, limit=100, tokenizer=tokenizer)
        # The marker is part of the result, so the *result* is what has to
        # fit - not the body alone.
        self.assertLessEqual(len(tokenizer(cut)), 100)
        self.assertIn(TRUNCATION_MARKER, cut)

    def test_a_limit_that_is_smaller_than_the_marker_still_says_something(self):
        tokenizer = real_tokenizer()
        if tokenizer is None:
            self.skipTest("no tokenizer is available")
        cut = cap_body("word " * 5000, limit=5, tokenizer=tokenizer)
        self.assertTrue(cut)
        self.assertLessEqual(len(tokenizer(cut)), 20)

    def test_a_limit_of_zero_cuts_nothing(self):
        body = "a body"
        self.assertEqual(cap_body(body, limit=0), body)

    def test_the_truncation_keeps_a_prefix(self):
        text = "abcdefghij"
        self.assertTrue(truncate_to_tokens(text, limit=1, tokenizer=lambda t: t.split()).startswith("a"))


# ---------------------------------------------------------------------------
# The tools
# ---------------------------------------------------------------------------


class TestTheTools(unittest.TestCase):
    """The two tools the model calls."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_a_machine_without_skills_gets_no_tools(self):
        self.assertEqual(get_skill_tools(roots=[self.root]), [])

    def test_a_machine_with_skills_gets_the_two_tools(self):
        write_skill(self.root, "deploy", "Deploy it.")
        names = [tool.metadata.name for tool in get_skill_tools(roots=[self.root])]
        self.assertEqual(names, ["list_skills", "activate_skill"])

    def test_the_catalog_is_returned_by_list_skills(self):
        write_skill(self.root, "deploy", "Deploy it.")
        tools = get_skill_tools(roots=[self.root])
        catalog = tools[0].fn()
        self.assertIn("deploy", catalog)
        self.assertIn("Deploy it.", catalog)

    def test_the_body_is_returned_by_activate_skill(self):
        write_skill(self.root, "deploy", "Deploy it.", body="run the tests first")
        tools = get_skill_tools(roots=[self.root])
        body = tools[1].fn(name="deploy")
        self.assertIn("run the tests first", body)
        self.assertIn("deploy", body)

    def test_an_unknown_name_is_reported(self):
        write_skill(self.root, "deploy", "Deploy it.")
        tools = get_skill_tools(roots=[self.root])
        answer = tools[1].fn(name="nope")
        self.assertIn("no skill called 'nope'", answer)
        self.assertIn("deploy", answer)

    def test_the_schema_of_activate_skill_is_not_an_enum(self):
        # An enum grows with every skill the operator writes, and it is
        # paid on every request.  The names come from list_skills.
        write_skill(self.root, "deploy", "Deploy it.")
        tools = get_skill_tools(roots=[self.root])
        schema = tools[1].metadata.get_parameters_dict()
        self.assertNotIn("enum", json.dumps(schema))


# ---------------------------------------------------------------------------
# The cost — the invariant the whole feature is about
# ---------------------------------------------------------------------------


class TestTheCost(unittest.TestCase):
    """The fixed cost of the feature must not grow with the skills."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _fixed_cost(self, count: int) -> int:
        """The tokens the feature costs on every request, with *count* skills."""
        make_skills(self.root, count)
        skills = discover_skills([self.root])
        tools = get_skill_tools(skills=skills)
        section = render_prompt_section(skills)

        tokenizer = real_tokenizer()
        if tokenizer is None:
            self.skipTest("no tokenizer is available")

        return len(tokenizer(section)) + schema_tokens(tools)

    def test_the_fixed_cost_is_the_same_for_one_and_for_fifty_skills(self):
        costs: List[int] = [self._fixed_cost(count) for count in (1, 5, 20, 50)]
        self.assertEqual(
            len(set(costs)),
            1,
            f"the fixed cost grows with the number of skills: {costs}",
        )

    def test_the_fixed_cost_is_small_against_the_prompt_budget(self):
        # The budget of the operator's model: 8192 tokens of window, a
        # reserve of 20% for the answer.
        from components.context_guard import context_budget

        cost = self._fixed_cost(20)
        budget = context_budget(8192)
        self.assertLess(
            cost / budget,
            0.05,
            f"the skills cost {cost} of the {budget}-token budget",
        )

    def test_the_catalog_in_the_prompt_would_have_grown(self):
        # The design that was rejected, measured here so that the reason
        # for the design is a test and not a comment.
        make_skills(self.root, 5)
        skills = discover_skills([self.root])

        tokenizer = real_tokenizer()
        if tokenizer is None:
            self.skipTest("no tokenizer is available")

        cheap = len(tokenizer(render_prompt_section(skills)))
        catalog = len(tokenizer(render_catalog(skills)))
        self.assertLess(
            cheap,
            catalog,
            "the prompt section must be cheaper than the catalog",
        )


# ---------------------------------------------------------------------------
# The wiring
# ---------------------------------------------------------------------------


class TestBuildSkills(unittest.TestCase):
    """The one call the orchestrators make."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        # The home of the operator is empty in these tests: the skills of
        # the machine of the operator must not decide what a test finds.
        home = self.root / "home"
        home.mkdir()
        self.home = home
        patcher = mock.patch.dict(os.environ, {"HOME": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_disabled_feature_costs_nothing(self):
        write_skill(self.root, "deploy", "Deploy it.")
        tools, section, skills = build_skills(
            enabled=False, dirs=str(self.root), project_root=self.root
        )
        self.assertEqual(tools, [])
        self.assertEqual(section, "")
        self.assertEqual(skills, [])

    def test_an_empty_folder_costs_nothing(self):
        """A machine without any skill gets no tools at all.

        The assets of the agent are hidden here: an installation that
        ships no skill costs nothing, and the feature is not there.
        """
        hide_assets(self, self.root)
        tools, section, skills = build_skills(
            dirs=str(self.root), project_root=self.root
        )
        self.assertEqual(tools, [])
        self.assertEqual(section, "")
        self.assertEqual(skills, [])

    def test_the_tools_the_section_and_the_skills_come_together(self):
        hide_assets(self, self.root)
        write_skill(self.root, "deploy", "Deploy it.")
        tools, section, skills = build_skills(
            dirs=str(self.root), project_root=self.root
        )
        self.assertEqual(len(tools), 3)
        self.assertIn("list_skills", section)
        self.assertEqual(len(skills), 1)

    def test_the_skills_of_the_project_are_found_in_the_project_path(self):
        """The ``skills`` folder under the path of the project is found.

        This is the rule the operator asked for: the agent looks for the
        folder under the path of the project it works in, at start-up, and
        the procedures it holds are the ones of that project.
        """
        hide_assets(self, self.root)
        project = self.root / "project"
        write_skill(project / "skills", "deploy", "The one of the project.")

        _, _, skills = build_skills(
            dirs=str(self.root), project_root=project
        )

        self.assertEqual([skill.name for skill in skills], ["deploy"])
        self.assertEqual(
            skills[0].description, "The one of the project."
        )

    def test_the_local_skills_of_the_project_are_found_in_the_project_path(self):
        """The ``.torvalds/skills`` folder under the project is found too.

        The local folder of the agent is the **last** root: the copy that
        is written into it is the one that is loaded.
        """
        hide_assets(self, self.root)
        project = self.root / "project"
        write_skill(
            project / ".torvalds" / "skills", "deploy", "The local one."
        )

        _, _, skills = build_skills(
            dirs=str(self.root), project_root=project
        )

        self.assertEqual([skill.name for skill in skills], ["deploy"])
        self.assertEqual(skills[0].description, "The local one.")

    def test_the_project_wins_over_the_setting(self):
        """The setting never removes the skills of the project."""
        hide_assets(self, self.root)
        project = self.root / "project"
        write_skill(project / "skills", "deploy", "The one of the project.")
        write_skill(self.root / "pack", "deploy", "The one of the pack.")

        _, _, skills = build_skills(
            dirs=str(self.root / "pack"), project_root=project
        )

        self.assertEqual(len(skills), 1)
        self.assertEqual(
            skills[0].description, "The one of the project."
        )

    def test_the_source_of_a_skill_carries_no_path_of_the_machine(self):
        """A loaded skill says where it came from — without a private path.

        The line is in the conversation the operator reads, and the path of
        the machine of the operator — the home, the account, the working
        copy — never leaves the machine.  The path of the project is
        written the way a documentation writes it.
        """
        project = self.root / "project"
        write_skill(project / "skills", "deploy", "The one of the project.")

        tools, _, _ = build_skills(dirs=str(self.root), project_root=project)
        body = tools[1].fn(name="deploy")

        self.assertIn("Source: skills/deploy/SKILL.md", body)
        self.assertNotIn(str(self.home), body)

    def test_the_source_of_a_local_skill_carries_no_path_of_the_machine(self):
        """The local folder of the agent is written the same way."""
        project = self.root / "project"
        write_skill(
            project / ".torvalds" / "skills", "deploy", "The local one."
        )

        tools, _, _ = build_skills(dirs=str(self.root), project_root=project)
        body = tools[1].fn(name="deploy")

        self.assertIn("Source: .torvalds/skills/deploy/SKILL.md", body)
        self.assertNotIn(str(self.home), body)

    def test_the_body_limit_is_passed_on(self):
        write_skill(self.root, "deploy", "Deploy it.", body="word " * 5000)
        tools, _, _ = build_skills(
            dirs=str(self.root),
            body_token_limit=DEFAULT_BODY_TOKEN_LIMIT,
            project_root=self.root,
        )
        body = tools[1].fn(name="deploy")
        self.assertIn(TRUNCATION_MARKER, body)


if __name__ == "__main__":
    unittest.main()
