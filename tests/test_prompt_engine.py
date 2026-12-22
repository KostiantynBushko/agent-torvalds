"""
The per-turn project block of the system prompt renders.

The block has never rendered.  The orchestrator builds the prompt without a
question (``SYSTEM_PROMPT = build_system_prompt()``), so no project is
detected and the block is skipped; and when the block *was* reached it
raised before printing a line, because its template carried
``${confidence:.2f}`` — a format specification, which ``string.Template``
cannot read:

    ValueError: Invalid placeholder in string: line 7, col 13

What is pinned here:

* a question renders the block, and it does not raise;
* the confidence is printed with two decimals, and the number is formatted
  by the code that substitutes it, not by the template;
* a template placeholder carrying a format specification is refused by the
  rule, so the same defect cannot be written again;
* an empty question renders no block — today's cost, stated rather than
  discovered later.

The workspace is a temporary directory: the test reads no project of the
machine and writes none.

Run with:
    pytest tests/test_prompt_engine.py -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from project_manager.prompt_engine import (  # noqa: E402
    PROJECT_CONTEXT_TEMPLATE,
    PromptTemplateEngine,
)

#: The shape of a placeholder that carries a format specification — the
#: defect this file exists for.  ``Template`` reads ``$name`` and
#: ``${name}``; ``${name:.2f}`` is not a placeholder to it.
FORMAT_SPECIFICATION = r"\$\{[^}]*:"

#: The project the fixture registers.  Its path is a name of its own, not
#: the directory the tests run in, so the detection reaches the fallback of
#: the last strategy and the answer is the same on every machine.
FIXTURE_PROJECT = {
    "name": "demo-project",
    "path": "demo-project",
    "type": "Python",
    "confidence": 0.75,
    "git_repo": True,
    "git_branch": "develop",
    "metadata": {
        "description": "A project that exists only in this test",
        "framework": "none",
        "language_version": "3.12",
    },
}


def write_workspace(root: Path, project=None) -> Path:
    """Write a workspace file holding one project, and return the root."""
    config = {
        "version": "1.0",
        "workspace_path": str(root),
        "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
        "projects": [FIXTURE_PROJECT if project is None else project],
    }
    (root / ".agentworkspace.json").write_text(
        json.dumps(config, indent=2), encoding="utf-8"
    )
    return root


class PromptEngineTestCase(unittest.TestCase):
    """A prompt engine over a temporary workspace."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = write_workspace(Path(self._tmp.name))
        self.engine = PromptTemplateEngine(workspace_path=str(self.workspace))

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestTheActiveProjectBlock(PromptEngineTestCase):
    """What a question renders."""

    def test_a_question_renders_the_active_project_block(self) -> None:
        """The defect: this call raised before it printed a line."""
        prompt = self.engine.generate_prompt("hello")

        self.assertIsInstance(prompt, str)
        self.assertIn("### Active Project: demo-project (Python)", prompt)
        self.assertIn("Framework: none", prompt)
        self.assertIn("Git Branch: develop", prompt)

    def test_the_confidence_is_printed_with_two_decimals(self) -> None:
        prompt = self.engine.generate_prompt("hello")

        self.assertIn("Confidence: 0.75", prompt)

    def test_a_project_without_a_confidence_is_printed_as_zero(self) -> None:
        """A registered project that carries no number still renders."""
        project = dict(FIXTURE_PROJECT)
        project.pop("confidence")
        self.workspace = write_workspace(Path(self._tmp.name), project)
        engine = PromptTemplateEngine(workspace_path=str(self.workspace))

        prompt = engine.generate_prompt("hello")

        self.assertIn("Confidence: 0.00", prompt)

    def test_an_empty_question_renders_no_block(self) -> None:
        """Today's cost, pinned: the block is paid for by a question."""
        prompt = self.engine.generate_prompt("")

        self.assertNotIn("### Active Project", prompt)
        self.assertIn("### Registered Projects", prompt)


class TestTheTemplate(unittest.TestCase):
    """The rule that keeps the defect from being written again."""

    def test_no_placeholder_carries_a_format_specification(self) -> None:
        self.assertNotRegex(PROJECT_CONTEXT_TEMPLATE, FORMAT_SPECIFICATION)

    def test_string_template_can_substitute_every_placeholder(self) -> None:
        """Every identifier the template names is a placeholder it can read."""
        template = Template(PROJECT_CONTEXT_TEMPLATE)
        names = set(template.get_identifiers())
        self.assertEqual(
            names,
            {
                "name",
                "type",
                "path",
                "description",
                "framework",
                "language_version",
                "confidence",
                "git_repo",
                "git_branch",
            },
        )

        rendered = template.substitute({name: "x" for name in names})

        self.assertIn("Confidence: x", rendered)


if __name__ == "__main__":
    unittest.main()
