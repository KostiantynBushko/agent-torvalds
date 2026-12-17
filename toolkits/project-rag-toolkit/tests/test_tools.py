"""The boundary: every failure of the engine leaves as a sentence, never a raise.

The proposal puts this boundary in the adapter and not in the engine
(section 9.3): an agent that dies because an optional knowledge layer is
missing is an agent that turned a knowledge layer into a dependency.  These
tests hold the toolkit to it, with a real index over a fixture corpus and with
an index that refuses on purpose.

No network, no model, no database: the fixture embedder of the engine is used
throughout, and every settings object is given its root as an argument.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest

from RAG import (
    CorpusError,
    EmbedderMismatch,
    EmbedderUnavailable,
    IndexCorrupt,
    IndexIncompatible,
    IndexMissing,
    IndexStale,
    ProjectRagError,
)

from ..settings import ProjectRagSettings
from ..tools import ProjectRag, project_index_status, render_chunks, search_project, warm_index
from .conftest import CORPUS, RARE_FILE, RARE_WORD

#: One rendered hit: ``path:first-last`` and a score.
HIT = re.compile(r"^\S+:\d+-\d+  \(\d\.\d\d\)$", re.MULTILINE)


def _hits(text: str) -> list[str]:
    """Return the locations of the hits in a rendered answer."""
    return [line.split("  ")[0] for line in HIT.findall(text)]


def _assert_no_machine_path(text: str, root: Path) -> None:
    """A path of the machine must not leave it — Rule 7, on the tool's output."""
    assert str(root) not in text, f"the answer carries the absolute path: {text}"
    assert "/home/" not in text
    assert str(Path.home()) not in text


class TestSearch:
    """The answer of ``search_project``: locations and text, best first."""

    def test_the_chunk_that_carries_the_word_comes_back(self, built: ProjectRagSettings):
        """A query built from a rare identifier finds the file that holds it."""
        text = search_project(RARE_WORD, settings=built)

        assert RARE_FILE in text
        assert RARE_WORD in text

    def test_every_hit_is_a_pointer_with_its_lines(self, built: ProjectRagSettings):
        """A chunk is a pointer into a file, so the location is in the answer."""
        text = search_project(RARE_WORD, settings=built)

        assert _hits(text), f"no path:first-last in the answer: {text}"
        for location in _hits(text):
            path, lines = location.rsplit(":", 1)
            first, last = (int(part) for part in lines.split("-"))
            assert (built.root / path).is_file()
            assert 1 <= first <= last

    def test_the_answer_says_what_it_is(self, built: ProjectRagSettings):
        """The model has to know that the blocks are chunks and not an answer."""
        text = search_project(RARE_WORD, settings=built)

        assert text.startswith("the ")
        assert "path:first-last" in text

    def test_k_is_the_number_of_chunks(self, built: ProjectRagSettings):
        """The model can ask for one chunk, or for four."""
        assert len(_hits(search_project(RARE_WORD, 1, settings=built))) == 1

        more = search_project(RARE_WORD, 4, settings=built)
        assert 1 < len(_hits(more)) <= 4

    def test_a_k_of_zero_means_the_configured_number(self, built: ProjectRagSettings):
        """The adapter passes ``0`` for "the default", and nothing else happens."""
        two = replace(built, tool_top_k=2)

        assert len(_hits(search_project(RARE_WORD, 0, settings=two))) == 2

    def test_a_word_of_no_file_still_comes_back_with_its_score(self, built: ProjectRagSettings):
        """The engine returns the k nearest and never fewer — and says how near.

        A score of ``0.00`` is the honest statement that the chunk shares
        nothing with the question.  There is no floor in this change: a floor
        would behave differently for the two embedders, and a suite that has to
        explain that is a suite that lies about one of them.
        """
        text = search_project("xyzzynotaword", settings=built)

        assert _hits(text), "the engine returns the nearest chunks, near or not"
        assert "(0.00)" in text

    def test_the_answer_carries_no_absolute_path(self, built: ProjectRagSettings):
        """Rule 7: the store and the prompt hold paths relative to the root."""
        _assert_no_machine_path(search_project(RARE_WORD, settings=built), built.root)


class TestSearchAgainstWhatRefuses:
    """Each refusal of the engine is a sentence with what to run about it."""

    def test_an_index_that_was_never_built_says_how_to_build_it(self, settings):
        """The most common first failure, and the one line that fixes it."""
        text = search_project(RARE_WORD, settings=settings)

        assert "there is no index at .index" in text
        assert "python -m RAG build" in text
        assert "Traceback" not in text

    def test_an_index_behind_the_project_still_answers_and_says_so(
        self, built: ProjectRagSettings
    ):
        """The useful default for a conversation: the answer plus its age."""
        (built.root / "README.md").write_text("a line the index has not seen\n", encoding="utf-8")

        text = search_project(RARE_WORD, settings=built)

        assert RARE_FILE in text, "a stale index must still answer"
        assert "the index is behind the project" in text
        assert "1 file(s) have changed" in text

    def test_an_index_of_another_shape_is_a_sentence(self, built: ProjectRagSettings):
        """Chunks of another size are not the same units (section 9.2)."""
        other = replace(built, engine=replace(built.engine, chunk_chars=400))

        text = search_project(RARE_WORD, settings=other)

        assert "the index is incompatible with these settings" in text
        assert _hits(text) == []

    def test_an_empty_query_is_the_callers_mistake_and_not_a_raise(
        self, built: ProjectRagSettings
    ):
        """A model that sends nothing gets one line back, not a broken tool."""
        text = search_project("   ", settings=built)

        assert "the query is empty" in text
        assert "Ask again" in text

    @pytest.mark.parametrize(
        "error",
        [
            CorpusError("the project root is not a directory"),
            IndexMissing("the index"),
            IndexStale(["a.py"]),
            IndexCorrupt("meta.json", "truncated"),
            IndexIncompatible("chunk_chars 1000, not 400"),
            EmbedderUnavailable("nomic-embed-text", "http://localhost:11434"),
            EmbedderMismatch("ollama:nomic-embed-text", "hash-256"),
        ],
    )
    def test_every_typed_error_becomes_one_sentence(
        self, monkeypatch, built: ProjectRagSettings, error: ProjectRagError
    ):
        """The whole hierarchy of section 9.1, held to the same contract."""

        class Refusing(ProjectRag):
            def index(self):
                raise error

        text = Refusing(settings=built).search(RARE_WORD)

        assert error.message in text
        if error.hint:
            assert error.hint in text

    def test_a_caller_that_raises_finds_nothing_running_through(self, monkeypatch):
        """Belt and braces: whatever the engine raises, the tool returns a str."""
        settings = ProjectRagSettings(enabled=True)

        class Exploding(ProjectRag):
            def index(self):
                raise RuntimeError("the engine broke")

        with pytest.raises(RuntimeError):
            # An untyped failure is a defect and is **not** swallowed: the
            # boundary is for the failures the engine named, not for bugs.
            Exploding(settings=settings).search("anything")


class TestStatus:
    """What the index holds, and how far it is from the project."""

    def test_a_project_without_an_index_is_told_to_build_one(self, settings):
        """The one command the operator runs, named in the answer."""
        text = project_index_status(settings=settings)

        assert "there is no index for this project yet" in text
        assert "python -m RAG build" in text

    def test_a_fresh_index_says_what_it_holds(self, built: ProjectRagSettings):
        """Chunks, files, the embedder and the size of a chunk."""
        text = project_index_status(settings=built)

        assert "chunk(s) of" in text
        assert "hash-256" in text
        assert "1000 characters" in text
        assert "It matches the project" in text

    def test_a_stale_index_names_the_files_that_moved(self, built: ProjectRagSettings):
        """The operator decides with the file names, not with a count."""
        (built.root / "README.md").write_text("changed\n", encoding="utf-8")

        text = project_index_status(settings=built)

        assert "1 file(s) have changed since" in text
        assert "README.md" in text

    def test_an_incompatible_index_says_what_to_do(self, built: ProjectRagSettings):
        """A rebuild from nothing, named as the repair."""
        other = replace(built, engine=replace(built.engine, chunk_chars=400))

        text = project_index_status(settings=other)

        assert "cannot be used with these settings" in text
        assert "python -m RAG build" in text

    def test_the_status_carries_no_absolute_path(self, built: ProjectRagSettings):
        """Rule 7 on the other tool as well."""
        _assert_no_machine_path(project_index_status(settings=built), built.root)


class TestWarm:
    """The decision of phase E about the start of a session."""

    def test_the_first_index_is_never_built_at_start_up(self, settings):
        """Thousands of embedding calls are not spent without being asked."""
        note = warm_index(settings=settings)

        assert "will not build the first one by itself" in note
        assert not (settings.root / settings.index_dir).exists(), "an index was written"

    def test_an_index_that_is_fresh_has_nothing_to_say(self, built: ProjectRagSettings):
        """A build that would embed nothing is not a reason to log a line."""
        assert warm_index(settings=built) is None

    def test_one_edited_file_costs_its_own_chunks(self, built: ProjectRagSettings):
        """The whole point of the incremental rebuild, through the adapter."""
        total = len(_hits(search_project(RARE_WORD, 20, settings=built)))
        (built.root / "README.md").write_text("a new line\n" * 3, encoding="utf-8")

        note = warm_index(settings=built)

        embedded = int(re.search(r"(\d+) chunk\(s\) embedded", note).group(1))
        assert 0 < embedded < total, note
        assert "It matches the project" in project_index_status(settings=built)

    def test_an_index_of_another_shape_is_not_rebuilt_at_start_up(
        self, built: ProjectRagSettings
    ):
        """A change of the chunk size is a build from nothing, and says so."""
        other = replace(built, engine=replace(built.engine, chunk_chars=400))

        note = warm_index(settings=other)

        assert "not rebuilt at start-up" in note

    def test_a_disabled_feature_does_nothing_at_all(self, settings):
        """Off means off: no build, no read, no note."""
        assert warm_index(settings=replace(settings, enabled=False)) is None

    def test_an_operator_can_switch_the_warming_off(self, built: ProjectRagSettings):
        """A session that must not write is a session that says so."""
        (built.root / "README.md").write_text("changed\n", encoding="utf-8")

        assert warm_index(settings=replace(built, warm=False)) is None
        assert project_index_status(settings=built).count("have changed since") == 1


class TestRendering:
    """The text of an answer, without an index behind it."""

    def test_a_search_without_hits_names_the_question(self):
        """The model reads what was asked and that nothing matched it."""
        text = render_chunks("a question about nothing", [])

        assert "a question about nothing" in text
        assert "no chunk of the project is near" in text

    def test_the_note_comes_after_the_hits(self):
        """The chunks are the answer; the staleness is a footnote to it."""
        text = render_chunks("q", [], note="(the index is behind the project)")

        assert text.endswith("(the index is behind the project)")

    def test_the_corpus_of_the_fixture_is_what_the_tests_expect(self, corpus):
        """The fixture corpus, held to the words the tests are written around."""
        assert sorted(CORPUS) == sorted(
            str(path.relative_to(corpus)) for path in corpus.rglob("*") if path.is_file()
        )
        assert (corpus / RARE_FILE).read_text(encoding="utf-8").count(RARE_WORD) == 1
        for name in CORPUS:
            if name != RARE_FILE:
                assert RARE_WORD not in (corpus / name).read_text(encoding="utf-8")
