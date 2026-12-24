"""
The artifact of a run -- the answer of the pane, written to a file.

The feature is one hot-key, and the tests hold the four things the key
promises and the three it refuses:

* **the place** -- an artifact of a run in a project is written at the
  root of that project, under ``.torvalds/artifacts/``; an artifact of
  a run on its own is written under ``~/.torvalds/artifacts/``.  The
  directory is created on the first press, because the operator pressed
  a key and not a path;
* **the content** -- the file is two unnumbered sections under a header:
  `## Operator Request` carries the words of the operator, `## Agent
  Response` carries the exchange of the run and then the document the
  pane showed, exactly; the header names the session, the project, the
  model and the tokens, and **not** the prompt;
* **the name** -- the date, the time and a word of the prompt, and two
  presses are two files;
* **the refusals** -- a document that is not the answer of a run, and
  an answer that is still being written, write nothing and say why;
* **the failure** -- a directory that cannot be written is a
  notification, and the TUI keeps running.

Every test writes into a temporary directory of its own: a test that
names a home is a test that fails on another machine, and one that
writes into it is a test that edits the machine of the operator.

Run with:
    pytest tests/test_tui_artifact.py -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components import artifact  # noqa: E402
from components.tui import hotkeys  # noqa: E402
from components.tui.state_bridge import TuiState  # noqa: E402
from components.tui.turns import RunTranscript  # noqa: E402

ANSWER = "The pane follows the end of the answer while it is written."
PROMPT = "How does the document pane scroll?"


# ---------------------------------------------------------------------------
# The fixtures
# ---------------------------------------------------------------------------

def an_app(**kwargs):
    """A TUI application that is not running."""
    from components.tui.tui_app import TuiApp

    return TuiApp(
        agent=MagicMock(),
        prompt_handler_fn=MagicMock(),
        state=TuiState(),
        console=MagicMock(),
        **kwargs,
    )


def an_answer(app, text: str = ANSWER, prompt: str = PROMPT) -> None:
    """Put the answer of a run on the pane of the application."""
    app.state.set_busy(True, prompt)
    app.state.set_markdown_content(text, answer_is_complete=True)
    app.state.set_busy(False)


def the_files(directory: Path) -> list:
    """The artifacts in a directory, by name."""
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.iterdir() if path.is_file())


class ATemporaryPlace(unittest.TestCase):
    """A test that writes into a directory of its own, and removes it."""

    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.place = Path(self._temporary.name)
        self.home = self.place / "home"
        self.home.mkdir()
        self.root = self.place / "the-project"
        self.root.mkdir()

    def tearDown(self):
        self._temporary.cleanup()

    def artifacts_of_the_project(self) -> Path:
        """The directory an artifact of a run in the project lands in."""
        return self.root / ".torvalds" / "artifacts"


# ---------------------------------------------------------------------------
# The place
# ---------------------------------------------------------------------------

class TestThePlace(ATemporaryPlace):
    """Where the artifact of a run is written."""

    def test_a_run_in_a_project_writes_at_the_root_of_the_project(self):
        """The artifact stays with the code it is about."""
        app = an_app()
        app.state.project_path = str(self.root)
        app.state.active_project = "the-project"
        an_answer(app)

        app._hotkey_artifact_save()

        written = the_files(self.artifacts_of_the_project())
        self.assertEqual(len(written), 1, "the artifact was not written")
        self.assertIn(
            ANSWER,
            written[0].read_text(encoding="utf-8"),
            "the artifact does not carry the answer",
        )

    def test_a_run_on_its_own_writes_to_the_directory_of_the_machine(self):
        """Without a project, the artifact goes under the home."""
        app = an_app()
        app.state.project_path = ""
        an_answer(app)

        with patch.object(artifact.Path, "home", return_value=self.home):
            app._hotkey_artifact_save()

        written = the_files(self.home / ".torvalds" / "artifacts")
        self.assertEqual(len(written), 1, "the artifact was not written")

    def test_the_directory_of_the_place_follows_the_work(self):
        """The place is a rule, and not a call site's guess."""
        self.assertEqual(
            artifact.artifacts_directory(str(self.root)),
            self.root / ".torvalds" / "artifacts",
        )
        self.assertEqual(
            artifact.artifacts_directory("", home=self.home),
            self.home / ".torvalds" / "artifacts",
        )

    def test_the_directory_is_created_on_the_first_press(self):
        """The operator pressed a key; a key has no path to get wrong."""
        app = an_app()
        app.state.project_path = str(self.root)
        an_answer(app)

        self.assertFalse((self.root / ".torvalds").exists())
        app._hotkey_artifact_save()

        self.assertTrue(
            self.artifacts_of_the_project().is_dir(),
            "the default directory was not created",
        )

    def test_the_press_says_where_the_file_went(self):
        """A file the operator cannot find is a file he does not have."""
        app = an_app()
        app.state.project_path = str(self.root)
        an_answer(app)

        app._hotkey_artifact_save()

        notice = app.state.get_notification() or ""
        self.assertIn("Artifact saved", notice)
        self.assertIn("artifacts", notice, "the notice does not name the place")


# ---------------------------------------------------------------------------
# What the file carries
# ---------------------------------------------------------------------------

class TestTheContent(ATemporaryPlace):
    """The header and the body of the artifact."""

    def setUp(self):
        super().setUp()
        self.app = an_app()
        self.app.state.project_path = str(self.root)
        self.app.state.active_project = "the-project"
        self.app.state.chat_session_name = "the-session"
        self.app.state.model_name = "the-model"

    def written(self) -> str:
        files = the_files(self.artifacts_of_the_project())
        self.assertTrue(files, "nothing was written")
        return files[0].read_text(encoding="utf-8")

    def test_the_body_is_the_document_the_pane_showed(self):
        """The body is what the operator saw, not a re-rendering."""
        document = f"{ANSWER}\n\n---\n\n**Request report**\n\n| Tokens | 42 |"
        an_answer(self.app, document)

        self.app._hotkey_artifact_save()

        self.assertTrue(
            self.written().endswith(document + "\n"),
            "the body is not the document of the pane, byte for byte",
        )

    def test_the_header_names_the_session_the_project_and_the_model(self):
        """The identity table says which run the file is of."""
        an_answer(self.app)

        self.app._hotkey_artifact_save()

        text = self.written()
        self.assertIn("| Session | the-session |", text)
        self.assertIn("| Project | the-project |", text)
        self.assertIn("| Model | the-model |", text)

    def test_the_header_no_longer_carries_the_prompt(self):
        """The request is a section of its own, and it is in the file once."""
        an_answer(self.app)

        self.app._hotkey_artifact_save()

        text = self.written()
        self.assertEqual(
            text.count(PROMPT), 1, "the request is in the file twice"
        )
        header = text.split(artifact.REQUEST_SECTION)[0]
        self.assertNotIn(PROMPT, header, "the prompt is still in the header")

    def test_the_header_says_none_when_the_run_has_none(self):
        """A header that says nothing is a header that hides the run."""
        transcript = RunTranscript()
        transcript.begin(PROMPT)

        text = artifact.render_artifact(ANSWER, transcript)

        self.assertIn("| Session | none |", text)
        self.assertIn("| Project | none |", text)
        self.assertIn("| Tokens | not measured |", text)

    def test_the_prompt_is_quoted_line_by_line(self):
        """A second line of a prompt that is not quoted is the answer."""
        transcript = RunTranscript()
        transcript.begin("first\nsecond")

        text = artifact.render_request(transcript)

        self.assertIn("> first\n> second", text)

    def test_the_tokens_of_the_run_are_in_the_header(self):
        stats = MagicMock(
            total_tokens=1500, total_prompt_tokens=1000,
            total_completion_tokens=500,
        )
        an_answer(self.app)
        self.app.state.last_stats = stats

        self.app._hotkey_artifact_save()

        self.assertIn("| Tokens | 1,500 (prompt 1,000, completion 500) |",
                      self.written())


# ---------------------------------------------------------------------------
# The sections
# ---------------------------------------------------------------------------

class TestTheSections(unittest.TestCase):
    """The two sections of the file, and the join of two of them."""

    def a_transcript(self, prompt: str = PROMPT) -> RunTranscript:
        """The record of a run that asked ``prompt``."""
        transcript = RunTranscript()
        transcript.begin(prompt)
        return transcript

    def test_the_two_sections_are_unnumbered(self):
        """A number in a heading makes somebody own the join."""
        text = artifact.render_artifact(ANSWER, self.a_transcript())

        self.assertIn(artifact.REQUEST_SECTION, text)
        self.assertIn(artifact.RESPONSE_SECTION, text)
        self.assertNotRegex(
            text, r"##\s*\d",
            "a section of the file carries a number",
        )

    def test_the_sections_come_in_the_order_of_the_run(self):
        """Request, then the exchange, then the answer."""
        text = artifact.render_artifact(ANSWER, self.a_transcript())

        self.assertLess(text.index(artifact.REQUEST_SECTION), text.index(PROMPT))
        self.assertLess(text.index(PROMPT), text.index(artifact.RESPONSE_SECTION))
        self.assertLess(text.index(artifact.RESPONSE_SECTION), text.index(ANSWER))

    def test_a_run_that_asked_nothing_has_no_request_section(self):
        """A heading with nothing under it is a section of silence."""
        text = artifact.render_artifact(ANSWER, self.a_transcript(""))

        self.assertNotIn(artifact.REQUEST_SECTION, text)
        self.assertIn(artifact.RESPONSE_SECTION, text)
        self.assertIn(ANSWER, text)

    def test_the_exchange_of_the_run_is_in_the_response(self):
        """The question and the answer are what the answer answers."""
        transcript = self.a_transcript()
        transcript.asked(
            "Should I install nginx first?", input_type="yesno", default="yes"
        )
        transcript.answered("yes", was_timeout=True)

        text = artifact.render_artifact(ANSWER, transcript)

        response = text.split(artifact.RESPONSE_SECTION)[1]
        self.assertIn("Should I install nginx first?", response)
        self.assertIn("the default was taken", response)
        self.assertLess(
            response.index("Should I install nginx first?"),
            response.index(ANSWER),
            "the exchange is drawn below the answer it produced",
        )

    def test_a_password_answer_stays_masked_in_the_file(self):
        """The mask is the rule of the record, and the file does not undo it."""
        transcript = self.a_transcript()
        transcript.asked("The root password?", input_type="password")
        transcript.answered("hunter2")

        text = artifact.render_artifact(ANSWER, transcript)

        self.assertIn("\u2022\u2022\u2022\u2022\u2022\u2022", text)
        self.assertNotIn("hunter2", text)

    def test_two_artifacts_concatenated_read_as_one_conversation(self):
        """The join is ``cat artifact1 artifact2 > chat.md``, in order."""
        first = self.a_transcript("How does the document pane scroll?")
        second = self.a_transcript("And what does Ctrl+A write?")

        chat = artifact.render_artifact(
            "The pane follows the end of the answer.",
            first,
            session="the-session",
            when=1766400000,
        ) + artifact.render_artifact(
            "It writes the run, in two sections.",
            second,
            session="the-session",
            when=1766400060,
        )

        answer_of_the_first = chat.index("The pane follows the end of the answer.")
        request_of_the_second = chat.index("And what does Ctrl+A write?")
        answer_of_the_second = chat.index("It writes the run, in two sections.")

        self.assertLess(
            chat.index("How does the document pane scroll?"),
            answer_of_the_first,
        )
        self.assertLess(
            answer_of_the_first,
            request_of_the_second,
            "the request of the second run does not follow the first answer",
        )
        self.assertLess(request_of_the_second, answer_of_the_second)
        self.assertEqual(
            chat.count(artifact.REQUEST_SECTION), 2,
            "the second run did not bring a request of its own",
        )


# ---------------------------------------------------------------------------
# The name
# ---------------------------------------------------------------------------

class TestTheName(ATemporaryPlace):
    """What the file is called, and two presses."""

    def test_the_name_carries_the_time_and_the_prompt(self):
        name = artifact.artifact_filename(
            "How does the document pane scroll?", when=1766400000
        )

        self.assertTrue(name.endswith(".md"))
        self.assertIn("how-does-the-document-pane-scroll", name)
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}-\d{6}-")

    def test_a_prompt_with_nothing_to_name_the_file_still_names_it(self):
        for prompt in ("", "   ", "!!!", "日本"):
            with self.subTest(prompt=prompt):
                name = artifact.artifact_filename(prompt, when=1766400000)
                self.assertIn(artifact.SLUG_FALLBACK, name)

    def test_the_slug_carries_no_slash_no_space_and_no_newline(self):
        """The name is typed again, on a terminal, to open the file."""
        name = artifact.artifact_filename("a/b c\nd\te", when=1766400000)

        self.assertNotIn("/", name)
        self.assertNotIn(" ", name)
        self.assertNotIn("\n", name)

    def test_two_presses_in_the_same_second_are_two_files(self):
        """An artifact the operator asked for is never the one he lost."""
        app = an_app()
        app.state.project_path = str(self.root)
        an_answer(app)

        app._hotkey_artifact_save()
        app._hotkey_artifact_save()

        written = the_files(self.artifacts_of_the_project())
        self.assertEqual(
            len(written), 2, "the second press wrote over the first"
        )
        self.assertEqual(
            len({path.name for path in written}), 2, "the two names collide"
        )


# ---------------------------------------------------------------------------
# The refusals
# ---------------------------------------------------------------------------

class TestTheRefusals(ATemporaryPlace):
    """The press that writes nothing, and says why."""

    def setUp(self):
        super().setUp()
        self.app = an_app()
        self.app.state.project_path = str(self.root)

    def test_a_document_that_is_not_an_answer_writes_nothing(self):
        """The output of a command is not the answer of a run."""
        self.app.state.set_markdown_content("# Statistics\n\n42 tools")

        self.app._hotkey_artifact_save()

        self.assertEqual(the_files(self.artifacts_of_the_project()), [])
        self.assertIn(
            "Nothing to save", self.app.state.get_notification() or ""
        )

    def test_an_answer_that_is_still_being_written_writes_nothing(self):
        """A half-written answer is not an artifact."""
        self.app.state.set_busy(True, PROMPT)
        self.app.state.markdown_content = "The pane fol"

        self.app._hotkey_artifact_save()

        self.assertEqual(the_files(self.artifacts_of_the_project()), [])
        self.assertIn(
            "still being written", self.app.state.get_notification() or ""
        )

    def test_a_cleared_pane_writes_nothing(self):
        """``\\clear`` takes the answer away, and the key goes with it."""
        an_answer(self.app)
        self.app.state.clear_markdown()

        self.app._hotkey_artifact_save()

        self.assertEqual(the_files(self.artifacts_of_the_project()), [])

    def test_a_directory_that_cannot_be_written_is_a_warning(self):
        """A file that cannot be written never stops the TUI."""
        a_file = self.place / "not-a-directory"
        a_file.write_text("x", encoding="utf-8")
        self.app.state.project_path = str(a_file)
        an_answer(self.app)

        self.app._hotkey_artifact_save()

        notice = self.app.state.get_notification() or ""
        self.assertIn("not written", notice)
        self.assertFalse(self.app.state.is_busy, "the TUI was left busy")

    def test_the_chord_does_not_eat_what_the_operator_is_typing(self):
        """The chord is live while the bar holds text, and it keeps it."""
        an_answer(self.app)
        self.app.state.input_buffer = "hello"

        self.app._handle_key("CTRL_A")

        self.assertEqual(self.app.state.input_buffer, "hello")
        self.assertEqual(
            len(the_files(self.artifacts_of_the_project())), 1,
            "the chord did not reach the action",
        )


# ---------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------

class TestTheRegistry(unittest.TestCase):
    """The row of the table.

    The pairing of the row with its setting -- one action, one setting,
    one default -- is held by ``tests/test_tui_hotkeys.py``, which walks
    the two lists in both directions.  What is checked here is that the
    row is the one the feature asks for: the chord, the scope, and a
    description the ``\\keys`` screen can show.
    """

    def test_the_row_exists_and_is_live_everywhere(self):
        rows = [
            binding for binding in hotkeys.HOT_KEYS
            if binding.action == hotkeys.ACTION_SAVE_ARTIFACT
        ]

        self.assertEqual(len(rows), 1, "the action has no single row")
        self.assertEqual(rows[0].keys, "CTRL_A")
        self.assertEqual(rows[0].scope, hotkeys.SCOPE_GLOBAL)
        self.assertEqual(rows[0].setting, "hotkeys.artifact_save")
        self.assertTrue(rows[0].description, "the row has no description")


if __name__ == "__main__":
    unittest.main()
