"""Rule R3 — no hidden state, one place that reads the environment.

Three properties, each with a test that fails when it is lost: the settings are
the defaults of the proposal, the environment reaches them through one function
that a test can call with a mapping, and nothing else in the package reads the
environment or keeps a module-level variable.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

import RAG
from RAG import Settings

#: The package itself, whose modules are scanned for module-level state.
PACKAGE = Path(RAG.__file__).resolve().parent

#: The module-level names that are not state: ``__all__`` is a declaration.
ALLOWED_ASSIGNMENTS = {"__all__"}


def test_the_defaults_are_the_table_of_the_proposal() -> None:
    """The defaults are the ones ``docs/proposals/rag-module.md`` prints."""
    settings = Settings()

    assert settings.root == Path(".")
    assert settings.chunk_chars == 1000
    assert settings.overlap_chars == 100
    assert settings.top_k == 5
    assert settings.exclude == ("tests/", "investigate/")
    assert settings.index_dir == ".torvalds/project/index"
    assert settings.max_file_bytes == 1_000_000
    assert settings.max_chunks == 20_000
    assert settings.embedder == "ollama"
    assert settings.embed_model == "nomic-embed-text"
    assert settings.ollama_base_url == "http://localhost:11434"


def test_every_variable_of_the_environment_is_read(tmp_path: Path) -> None:
    """Each documented variable reaches its field."""
    settings = Settings.from_env(
        root=tmp_path,
        env={
            "TORVALDS_RAG_CHUNK_CHARS": "500",
            "TORVALDS_RAG_OVERLAP_CHARS": "50",
            "TORVALDS_RAG_TOP_K": "3",
            "TORVALDS_RAG_EXCLUDE": "tests/, vendor/ ,",
            "TORVALDS_RAG_INDEX_DIR": ".cache/index",
            "TORVALDS_RAG_MAX_FILE_BYTES": "2048",
            "TORVALDS_RAG_MAX_CHUNKS": "100",
            "TORVALDS_RAG_EMBEDDER": "HASH",
            "TORVALDS_RAG_EMBED_MODEL": "another-model",
            "TORVALDS_OLLAMA_HOST": "http://example.invalid:11434/",
        },
    )

    assert settings.root == tmp_path
    assert settings.chunk_chars == 500
    assert settings.overlap_chars == 50
    assert settings.top_k == 3
    assert settings.exclude == ("tests/", "vendor/")
    assert settings.index_dir == ".cache/index"
    assert settings.max_file_bytes == 2048
    assert settings.max_chunks == 100
    assert settings.embedder == "hash"
    assert settings.embedder_name == "hash-256"
    assert settings.embed_model == "another-model"
    assert settings.ollama_base_url == "http://example.invalid:11434"


def test_the_base_url_falls_back_to_the_variable_of_ollama_itself() -> None:
    """``TORVALDS_OLLAMA_HOST`` wins, ``OLLAMA_HOST`` is the second chance."""
    assert Settings.from_env(env={"OLLAMA_HOST": "http://second:1234"}).ollama_base_url == (
        "http://second:1234"
    )
    assert (
        Settings.from_env(
            env={"OLLAMA_HOST": "http://second:1234", "TORVALDS_OLLAMA_HOST": "http://first:1"}
        ).ollama_base_url
        == "http://first:1"
    )


def test_an_empty_environment_is_the_defaults() -> None:
    """A mapping with nothing in it produces the defaults, and touches no global."""
    assert Settings.from_env(env={}) == Settings()


def test_the_settings_are_frozen() -> None:
    """A settings object a caller can change mid-build is a build that cannot be reproduced."""
    settings = Settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.chunk_chars = 10  # type: ignore[misc]


@pytest.mark.parametrize(
    "overrides",
    [
        {"chunk_chars": 0},
        {"overlap_chars": -1},
        {"overlap_chars": 1000},
        {"top_k": 0},
        {"max_file_bytes": -1},
        {"max_chunks": -1},
        {"exclude": ()},
        {"exclude": ("tests/", "")},
        {"index_dir": "../index"},
        {"embedder": "openai"},
        {"root": "not-a-path"},
    ],
)
def test_a_setting_that_cannot_work_is_refused(overrides: dict[str, object]) -> None:
    """A configuration that cannot produce a build fails before anything is read."""
    with pytest.raises(ValueError):
        Settings(**overrides)  # type: ignore[arg-type]


def test_the_index_may_not_be_written_outside_the_project(tmp_path: Path) -> None:
    """An absolute directory is the one way the store leaves the project (section 10)."""
    with pytest.raises(ValueError, match="relative"):
        Settings(root=tmp_path, index_dir=str(tmp_path / "index"))


@pytest.mark.parametrize("name", ["TORVALDS_RAG_CHUNK_CHARS", "TORVALDS_RAG_TOP_K"])
def test_a_variable_that_is_not_a_number_names_itself(name: str) -> None:
    """The message says which variable is wrong: an operator has six of them."""
    with pytest.raises(ValueError, match=name):
        Settings.from_env(env={name: "many"})


def test_the_index_lives_inside_the_project(tmp_path: Path) -> None:
    """The directory of the index is relative to the root, and never absolute."""
    settings = Settings(root=tmp_path, index_dir=".torvalds/project/index")
    assert settings.index_path == tmp_path / ".torvalds/project/index"
    assert settings.index_path.is_relative_to(tmp_path)


def test_the_embedder_name_is_the_one_the_index_records() -> None:
    """The name of the embedder is computed in one place, and it is a name and not a model."""
    assert Settings(embedder="ollama", embed_model="nomic-embed-text").embedder_name == (
        "ollama:nomic-embed-text"
    )
    assert Settings(embedder="hash").embedder_name == "hash-256"


def test_only_the_settings_read_the_environment() -> None:
    """``os.environ`` and ``getenv`` are read in ``settings.py`` and nowhere else.

    The seam exists so that every other module — and every test — is told what
    the environment says instead of asking it.
    """
    readers = {
        path.name
        for path in PACKAGE.glob("*.py")
        if "os.environ" in path.read_text(encoding="utf-8")
        or "getenv" in path.read_text(encoding="utf-8")
    }
    assert readers == {"settings.py"}


def test_the_package_holds_no_module_level_state() -> None:
    """No singleton, no constant, no "current index": everything is an argument.

    A module-level name is a name that two callers share, and the failure it
    causes is the one that cannot be reproduced.
    """
    assignment = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?::[^=\n]+)?=\s*\S")
    offenders: list[str] = []

    for path in sorted(PACKAGE.glob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            found = assignment.match(line)
            if found and found.group(1) not in ALLOWED_ASSIGNMENTS:
                offenders.append(f"{path.name}:{number}: {line.strip()}")

    assert offenders == []
