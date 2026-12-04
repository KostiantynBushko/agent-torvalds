"""
The ``\\state`` command — the effective state of the agent, and where it came from.

The command answers one question: **why is the pane the way it is?**
The state of the agent has three layers — the file of the project, the
global file and the built-in default — and the operator has to be able
to see which one won.

What the tests hold together:

* **the command is declared once**, in the registry, and it belongs to
  the TUI: the classic console has no panes, and it has nothing to
  remember;
* **every key is listed** with its value and the file it came from;
* **the keys that describe the file are not keys of the state** — the
  version of the shape and the moment it was written are not values the
  operator set;
* **the files are named**, and so is the file that is going to be
  written — the operator has to know where a change of a pane goes;
* **one key in detail** answers the same question for a single key;
* **a key the state does not carry says so**, and names the keys it
  does carry;
* **the problems are shown** — a file that could not be read, a value
  that cannot be used;
* **the command reaches the document pane** of the TUI.

Run with:
    pytest tests/test_state_view.py -v
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.command_registry import (  # noqa: E402
    FEATURE_TUI,
    HelpOptions,
    get_command_specs,
)
from components.state import Source, State  # noqa: E402
from components.state_view import (  # noqa: E402
    handle_state_markdown,
    parse_state_command,
    render_forget_hint_markdown,
    render_forgotten_markdown,
)
from components.tui.state_bridge import TuiState  # noqa: E402


def a_file(path: Path, document) -> Path:
    """Write a document into a file, and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


def a_store(tmp_path: Path, global_document=None, project_document=None) -> State:
    """A store with the files the test needs.

    Args:
        tmp_path: The directory of the test.
        global_document: The document of the global file.
        project_document: The document of the file of the project.

    Returns:
        The store.
    """
    path = tmp_path / "state" / "state.json"
    if global_document is not None:
        a_file(path, global_document)

    project_root = tmp_path / "project"
    if project_document is not None:
        a_file(
            project_root / ".torvalds" / "state.json",
            project_document,
        )
    else:
        project_root.mkdir(parents=True, exist_ok=True)

    return State(path=path, project_root=project_root, environ={})


def an_app(store: State = None):
    """A TUI application that is not running."""
    from components.tui.tui_app import TuiApp

    return TuiApp(
        agent=MagicMock(),
        prompt_handler_fn=MagicMock(),
        state=TuiState(),
        console=MagicMock(),
        state_store=store,
    )


# ---------------------------------------------------------------------------
# The declaration
# ---------------------------------------------------------------------------

class TestTheDeclaration:
    """The command is declared once, and it belongs to the TUI."""

    def test_the_command_is_in_the_registry(self):
        names = [spec.name for spec in get_command_specs(HelpOptions(tui=True))]
        assert "\\state" in names

    def test_the_command_belongs_to_the_tui(self):
        """The classic console has no panes, and nothing to remember."""
        spec = next(
            s
            for s in get_command_specs(HelpOptions(tui=True))
            if s.name == "\\state"
        )
        assert spec.feature == FEATURE_TUI

    def test_the_classic_console_does_not_have_the_command(self):
        """The console has no panes, and it has nothing to remember."""
        names = [spec.name for spec in get_command_specs(HelpOptions())]
        assert "\\state" not in names

    def test_the_registry_is_the_only_place_it_is_declared(self):
        """A command that is declared twice is a command that drifts."""
        source = (ROOT / "components" / "tui" / "tui_app.py").read_text(
            encoding="utf-8"
        )
        assert 'name="\\\\state"' not in source

    def test_the_usage_names_the_argument(self):
        spec = next(
            s
            for s in get_command_specs(HelpOptions(tui=True))
            if s.name == "\\state"
        )
        assert "key" in spec.usage


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

class TestTheTable:
    """The effective state, and where every value came from."""

    def test_every_key_is_listed_with_its_value(self, tmp_path):
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )

        output = handle_state_markdown(store, "")

        assert "ui.sidebar_view" in output
        assert "process" in output

    def test_the_file_every_key_came_from_is_named(self, tmp_path):
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
            project_document={"ui": {"progress_pane": False}},
        )

        output = handle_state_markdown(store, "")

        assert "the global file" in output
        assert "the project file" in output

    def test_the_keys_that_describe_the_file_are_not_keys(self, tmp_path):
        """The version of the shape and the moment of the write are not
        values the operator set."""
        store = a_store(
            tmp_path,
            global_document={
                "schema_version": 1,
                "updated_at": "2026-12-02T10:00:00Z",
                "ui": {"sidebar_view": "process"},
            },
        )

        output = handle_state_markdown(store, "")

        assert "schema_version" not in output
        assert "updated_at" not in output

    def test_the_files_are_named(self, tmp_path):
        store = a_store(tmp_path)

        output = handle_state_markdown(store, "")

        assert str(store.path) in output
        assert str(store.project_path) in output

    def test_the_file_that_is_written_is_named(self, tmp_path):
        """The operator has to know where a change of a pane goes."""
        store = a_store(tmp_path)

        output = handle_state_markdown(store, "")

        assert "the file that is written" in output
        assert str(store.target) in output

    def test_the_file_of_the_project_is_the_one_that_is_written(
        self, tmp_path
    ):
        """The file of the project wins when it is there."""
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
            project_document={"ui": {"progress_pane": False}},
        )

        output = handle_state_markdown(store, "")

        assert str(store.project_path) in output.split(
            "the file that is written"
        )[1]

    def test_an_empty_state_says_so(self, tmp_path):
        store = a_store(tmp_path)

        output = handle_state_markdown(store, "")

        assert "nothing to remember" in output

    def test_the_problems_are_shown(self, tmp_path):
        """A file that could not be read has to be seen."""
        path = tmp_path / "state" / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not json", encoding="utf-8")

        store = State(path=path, project_root=None, environ={})
        output = handle_state_markdown(store, "")

        assert "problems" in output


# ---------------------------------------------------------------------------
# One key
# ---------------------------------------------------------------------------

class TestOneKey:
    """One key in detail."""

    def test_one_key_is_shown_in_detail(self, tmp_path):
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )

        output = handle_state_markdown(store, "ui.sidebar_view")

        assert "ui.sidebar_view" in output
        assert "process" in output
        assert "the global file" in output

    def test_a_key_the_state_does_not_carry_says_so(self, tmp_path):
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )

        output = handle_state_markdown(store, "ui.nonsense")

        assert "does not carry" in output
        # The keys it does carry are named, so the operator can pick one.
        assert "ui.sidebar_view" in output


# ---------------------------------------------------------------------------
# The wiring
# ---------------------------------------------------------------------------

class TestTheWiring:
    """The command reaches the document pane."""

    def test_the_command_renders_into_the_document_pane(self, tmp_path):
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )
        app = an_app(store=store)

        app.state.input_buffer = "\\state"
        app._handle_enter_pressed()

        content = app.state.markdown_content
        assert "ui.sidebar_view" in content

    def test_the_command_with_a_key_renders_into_the_document_pane(
        self, tmp_path
    ):
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )
        app = an_app(store=store)

        app.state.input_buffer = "\\state ui.sidebar_view"
        app._handle_enter_pressed()

        content = app.state.markdown_content
        assert "ui.sidebar_view" in content

    def test_a_tui_without_a_store_says_so(self):
        """The TUI of the tests has no store, and it says so."""
        app = an_app(store=None)

        app.state.input_buffer = "\\state"
        app._handle_enter_pressed()

        content = app.state.markdown_content
        assert "not available" in content


# ---------------------------------------------------------------------------
# The forgetting
# ---------------------------------------------------------------------------

class TestTheForgetting:
    """The verb the command was missing."""

    def test_a_plain_argument_is_a_question(self):
        """``\\state ui.sidebar_view`` shows one key."""
        assert parse_state_command("ui.sidebar_view") == ("show", "ui.sidebar_view")

    def test_an_empty_argument_is_a_question(self):
        """``\\state`` shows everything."""
        assert parse_state_command("") == ("show", "")
        assert parse_state_command("   ") == ("show", "")

    def test_a_forget_is_a_forget(self):
        """``\\state forget ui.sidebar_view`` forgets one key."""
        assert parse_state_command("forget ui.sidebar_view") == (
            "forget",
            "ui.sidebar_view",
        )

    def test_a_forget_of_everything_is_a_forget(self):
        """``\\state forget all`` forgets every key."""
        assert parse_state_command("forget all") == ("forget", "all")

    def test_a_forget_without_a_key_asks_what(self):
        """The word alone is not enough to empty the files."""
        assert parse_state_command("forget") == ("forget", "")

    def test_the_answer_names_the_key_and_the_file(self, tmp_path):
        """The operator knows what is gone, and where it was."""
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )

        sources = {row.key: Source.short(row.source) for row in store.effective()}
        forgotten = ["ui.sidebar_view"] if store.forget("ui.sidebar_view") else []
        store.save()

        output = render_forgotten_markdown(store, forgotten, sources)

        assert "ui.sidebar_view" in output
        assert "forgotten" in output
        assert "the global file" in output

    def test_the_answer_of_a_forget_of_nothing_says_so(self, tmp_path):
        """A key that is not remembered has nothing to forget."""
        store = a_store(tmp_path)

        output = render_forgotten_markdown(store, [], {})

        assert "Nothing was forgotten" in output

    def test_the_answer_of_everything_names_the_keys(self, tmp_path):
        """Every key that was forgotten is listed."""
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )

        sources = {row.key: Source.short(row.source) for row in store.effective()}
        forgotten = store.forget_all()
        store.save()

        output = render_forgotten_markdown(
            store,
            forgotten,
            sources,
            everything=True,
        )

        assert "Every key is forgotten" in output
        assert "ui.sidebar_view" in output

    def test_the_answer_names_the_file_that_could_not_be_written(self, tmp_path):
        """A file that cannot be written is said, and not hidden."""
        store = a_store(
            tmp_path,
            global_document={"ui": {"sidebar_view": "process"}},
        )

        output = render_forgotten_markdown(
            store,
            ["ui.sidebar_view"],
            {},
            "the state file could not be written",
        )

        assert "could not be written" in output

    def test_the_hint_says_what_can_be_forgotten(self):
        """A word that empties the files is not typed by accident."""
        output = render_forget_hint_markdown()

        assert "forget" in output
        assert "all" in output
