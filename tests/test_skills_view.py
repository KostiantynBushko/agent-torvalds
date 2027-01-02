"""
Unit tests for ``components.tui.skills_view`` — the pane behind ``\\skills``.

Covers:
  - the label of a root: the assets, the operator, and the two of the project
  - the grouping: an empty root is left out, a disabled feature yields nothing
  - the priority: the last root that carries a name is the one that is loaded
  - the pane: the count in effect, the mark on an overridden copy, and the two
    cases in which there is no list at all
  - the short form of a path, and the rule that the home is written ``~``

Run with:
    pytest tests/test_skills_view.py -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _skill(name: str, description: str = "A procedure.", root: Path = Path(".")):
    """Return a Skill the way the discovery of a root returns it."""
    from components.skills import Skill

    return Skill(
        name=name,
        description=description,
        path=Path(root) / name / "SKILL.md",
        body="",
        scope="project",
    )


def _write_skill(root: Path, name: str, description: str = "A procedure.") -> None:
    """Write a minimal skill folder under *root*."""
    folder = Path(root) / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\nbody\n",
        encoding="utf-8",
    )


class _Settings:
    """The two settings the view reads, and nothing else."""

    def __init__(self, enabled: bool = True, dirs: str = ""):
        self._values = {"skills.enabled": enabled, "skills.dirs": dirs}

    def get(self, key, default=None):
        return self._values.get(key, default)


class TestTheLabelOfARoot(unittest.TestCase):
    """A root says where a skill came from, in words."""

    def setUp(self):
        from components.tui import skills_view

        self.view = skills_view

    def test_the_assets_are_labelled_as_bundled(self):
        from components.skills import agent_skills_root

        self.assertEqual(
            self.view.group_label(agent_skills_root()),
            "Bundled with the agent",
        )

    def test_the_local_folder_of_the_project_wins_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            local = project / ".torvalds" / "skills"
            local.mkdir(parents=True)

            self.assertEqual(
                self.view.group_label(local, project), "This project"
            )

    def test_the_skills_folder_of_a_third_party_project_is_told_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            own = project / "skills"
            own.mkdir(parents=True)

            self.assertEqual(
                self.view.group_label(own, project),
                "The project's `skills` folder",
            )

    def test_a_root_of_the_setting_is_an_extra_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                self.view.group_label(Path(tmp) / "shared", Path(tmp)),
                "Extra root",
            )

    def test_the_folder_of_the_operator_is_labelled_as_its_own(self):
        with patch.object(self.view, "root_scope", return_value="user"):
            self.assertEqual(
                self.view.group_label(Path("/somewhere/skills")),
                "Skills of the operator",
            )


class TestTheGrouping(unittest.TestCase):
    """The roots are read in the order of their priority."""

    def setUp(self):
        from components.tui import skills_view

        self.view = skills_view

    def test_a_root_without_a_skill_is_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            empty.mkdir()
            full = Path(tmp) / "full"
            _write_skill(full, "alpha")

            with patch.object(
                self.view, "skill_roots", return_value=[empty, full]
            ):
                groups = self.view.collect_skill_groups(settings=_Settings())

            self.assertEqual(len(groups), 1)
            self.assertEqual([s.name for s in groups[0].skills], ["alpha"])

    def test_a_root_that_does_not_exist_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(
                self.view,
                "skill_roots",
                return_value=[Path(tmp) / "missing"],
            ):
                self.assertEqual(
                    self.view.collect_skill_groups(settings=_Settings()), []
                )

    def test_a_switched_off_feature_reads_no_root(self):
        with patch.object(self.view, "skill_roots") as roots:
            groups = self.view.collect_skill_groups(
                settings=_Settings(enabled=False)
            )

        self.assertEqual(groups, [])
        roots.assert_not_called()

    def test_the_order_of_the_groups_is_the_order_of_the_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            second = Path(tmp) / "second"
            _write_skill(first, "alpha")
            _write_skill(second, "beta")

            with patch.object(
                self.view, "skill_roots", return_value=[first, second]
            ):
                groups = self.view.collect_skill_groups(settings=_Settings())

            self.assertEqual(
                [[s.name for s in g.skills] for g in groups],
                [["alpha"], ["beta"]],
            )


class TestThePriority(unittest.TestCase):
    """A later root replaces an earlier one of the same name."""

    def setUp(self):
        from components.tui import skills_view

        self.view = skills_view
        self.groups = [
            self.view.SkillGroup(
                label="Bundled with the agent",
                path=Path("assets/skills"),
                scope="agent",
                skills=(_skill("alpha", "The bundled one."),),
            ),
            self.view.SkillGroup(
                label="This project",
                path=Path(".torvalds/skills"),
                scope="project",
                skills=(_skill("alpha", "The local one."),),
            ),
        ]

    def test_the_last_root_that_carries_a_name_wins(self):
        self.assertEqual(self.view.winners(self.groups), {"alpha": 1})

    def test_the_pane_marks_the_copy_that_is_overridden(self):
        md = self.view.render_skills_markdown(self.groups)

        self.assertIn("**alpha** — The bundled one.", md)
        self.assertIn("*(overridden by This project)*", md)

    def test_the_pane_counts_what_is_in_effect_not_what_is_on_disk(self):
        md = self.view.render_skills_markdown(self.groups)

        self.assertIn("**1 in effect", md)

    def test_the_copy_that_wins_carries_no_mark(self):
        md = self.view.render_skills_markdown(self.groups)
        local_line = [
            line for line in md.splitlines() if "The local one." in line
        ]

        self.assertEqual(len(local_line), 1)
        self.assertNotIn("overridden", local_line[0])


class TestThePane(unittest.TestCase):
    """What the operator reads when there is nothing to read."""

    def setUp(self):
        from components.tui import skills_view

        self.view = skills_view

    def test_no_skill_at_all_is_a_sentence(self):
        md = self.view.render_skills_markdown([])

        self.assertIn("There are no skills on this machine.", md)
        self.assertIn("SKILL.md", md)

    def test_a_switched_off_feature_is_a_different_answer(self):
        md = self.view.render_skills_markdown([], enabled=False)

        self.assertIn("switched off", md)
        self.assertIn("skills.enabled", md)
        self.assertNotIn("There are no skills", md)

    def test_the_pane_names_the_roots_and_the_way_to_pin_a_skill(self):
        from components.skills import agent_skills_root

        groups = [
            self.view.SkillGroup(
                label="Bundled with the agent",
                path=agent_skills_root(),
                scope="agent",
                skills=(_skill("alpha"),),
            )
        ]
        md = self.view.render_skills_markdown(groups)

        self.assertIn("Bundled with the agent", md)
        self.assertIn(".torvalds/skills", md)
        self.assertIn("**pin**", md)


class TestTheShortFormOfAPath(unittest.TestCase):
    """The pane shows a path the operator reads, and the home is ``~``."""

    def setUp(self):
        from components.tui import skills_view

        self.view = skills_view

    def test_a_root_under_the_project_is_relative_to_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            root = project / ".torvalds" / "skills"

            self.assertEqual(
                self.view.display_path(root, project), ".torvalds/skills"
            )

    def test_a_root_under_the_home_is_written_with_a_tilde(self):
        home = Path(tempfile.mkdtemp())
        try:
            with patch.dict(os.environ, {"HOME": str(home)}):
                written = self.view.display_path(home / "skills", Path("/nowhere"))
            self.assertEqual(written, "~/skills")
        finally:
            for entry in sorted(home.rglob("*"), reverse=True):
                entry.rmdir() if entry.is_dir() else entry.unlink()
            home.rmdir()

    def test_a_root_under_neither_is_left_as_it_is(self):
        written = self.view.display_path(Path("/opt/shared/skills"), Path("/nowhere"))

        self.assertEqual(written, "/opt/shared/skills")


class _DispatchState:
    """The slice of the TUI state the command bar touches."""

    def __init__(self, text: str):
        self.input_buffer = text
        self.cursor_pos = 0
        self.command_history = []
        self.history_index = -1
        self.hitl_active = False
        self.hitl_future = None
        self.exit_requested = False
        self.content = None

    def set_markdown_content(self, content, answer_is_complete=False):
        self.content = content

    def show_notification(self, *args, **kwargs):
        pass

    def clear_markdown(self):
        self.content = ""


class TestTheCommandBar(unittest.TestCase):
    """The line the operator types reaches the pane."""

    def _press_enter(self, text: str):
        from types import SimpleNamespace

        from components.tui.tui_app import TuiApp

        stub = SimpleNamespace(
            state=_DispatchState(text),
            _awaiting_session=False,
            hitl_toggle=None,
            # The shell mode (#177) is a place the bar is not in: the
            # method reads the mode before it reads a command.
            shell_mode=SimpleNamespace(active=False),
        )
        # The command bar calls the method of the window; the window is not
        # built here, so the method that draws the pane is bound to the stub.
        stub._render_skill_list = lambda: TuiApp._render_skill_list(stub)
        TuiApp._handle_enter_pressed(stub)
        return stub.state

    def test_the_command_bar_routes_skills_to_the_pane(self):
        state = self._press_enter("\\skills")

        self.assertIn("# 📜 Skills", state.content)
        self.assertIn("in effect", state.content)

    def test_the_command_is_matched_whatever_the_case(self):
        state = self._press_enter("\\SKILLS")

        self.assertIn("# 📜 Skills", state.content)

    def test_the_command_empties_the_bar(self):
        state = self._press_enter("\\skills")

        self.assertEqual(state.input_buffer, "")


class TestTheRealDiscovery(unittest.TestCase):
    """The pane carries no path of the machine beyond the short form."""

    def test_the_home_of_the_operator_is_never_written_out(self):
        from components.tui.skills_view import (
            collect_skill_groups,
            render_skills_markdown,
        )

        md = render_skills_markdown(collect_skill_groups())

        self.assertNotIn(str(Path.home()), md)


if __name__ == "__main__":
    unittest.main()
