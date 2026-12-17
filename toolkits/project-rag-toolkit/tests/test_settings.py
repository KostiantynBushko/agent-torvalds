"""What the agent is told about its own retrieval, and what it is not.

The rules here are the ones that decide whether the feature can be switched off,
and whether an operator can tell what the agent will do from two variables.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from RAG import Settings

from ..settings import TOOL_TOP_K, ProjectRagSettings


class TestDefaults:
    """The defaults are the decision: off, warm, three chunks."""

    def test_the_index_is_off_by_default(self):
        """A feature that needs a build is not switched on behind the operator."""
        assert ProjectRagSettings().enabled is False

    def test_an_existing_index_is_warmed_by_default(self):
        """Warming a build that embeds nothing is free; the first build is not."""
        assert ProjectRagSettings().warm is True

    def test_the_tool_returns_three_chunks_by_default(self):
        """Three chunks of 1,000 characters are ~750 tokens — the tool's budget."""
        assert ProjectRagSettings().tool_top_k == TOOL_TOP_K == 3

    def test_the_engine_settings_are_the_engine_defaults(self):
        """The toolkit invents none of the engine's settings."""
        assert ProjectRagSettings().engine == Settings()


class TestFromEnv:
    """Two variables are this toolkit's; the rest belong to the engine."""

    def test_an_empty_environment_leaves_the_feature_off(self):
        """No variable at all is the documented default, not an error."""
        settings = ProjectRagSettings.from_env(env={})

        assert settings.enabled is False
        assert settings.warm is True
        assert settings.engine.embedder == "ollama"

    @pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on"])
    def test_the_feature_can_be_switched_on(self, value):
        """Every spelling a flag is written with, in one table."""
        assert ProjectRagSettings.from_env(env={"TORVALDS_PROJECT_INDEX": value}).enabled

    @pytest.mark.parametrize("value", ["false", "FALSE", "0", "no", "off", ""])
    def test_the_feature_can_be_switched_off(self, value):
        """And the same spellings, the other way."""
        assert not ProjectRagSettings.from_env(env={"TORVALDS_PROJECT_INDEX": value}).enabled

    def test_a_flag_that_is_not_a_flag_is_a_failure(self):
        """A typo in a switch must be said out loud, not read as "off"."""
        with pytest.raises(ValueError, match="TORVALDS_PROJECT_INDEX must be true or false"):
            ProjectRagSettings.from_env(env={"TORVALDS_PROJECT_INDEX": "maybe"})

    def test_warming_can_be_switched_off(self):
        """An operator who does not want a build at start-up says so."""
        settings = ProjectRagSettings.from_env(env={"TORVALDS_PROJECT_INDEX_WARM": "false"})

        assert settings.warm is False

    def test_the_engine_settings_come_from_the_engine_variables(self):
        """The chunk size and the exclusions are not spelled twice."""
        settings = ProjectRagSettings.from_env(
            env={
                "TORVALDS_RAG_CHUNK_CHARS": "400",
                "TORVALDS_RAG_EXCLUDE": "tests/",
                "TORVALDS_RAG_INDEX_DIR": ".index",
            }
        )

        assert settings.engine.chunk_chars == 400
        assert settings.engine.exclude == ("tests/",)
        assert settings.index_dir == ".index"

    def test_the_root_is_an_argument_and_never_a_variable(self):
        """A module that indexes its own directory silently is not this one."""
        settings = ProjectRagSettings.from_env(root=Path("/tmp/project"), env={})

        assert settings.root == Path("/tmp/project")

    def test_a_boolean_of_the_engine_is_not_read_here(self):
        """The two halves do not share a variable; the engine owns its own."""
        settings = ProjectRagSettings.from_env(env={"TORVALDS_RAG_EMBEDDER": "hash"})

        assert settings.engine.embedder == "hash"


class TestTheObject:
    """Frozen, checked, and able to point at another project."""

    def test_the_settings_are_frozen(self):
        """A settings object a caller can change halfway is not reproducible."""
        settings = ProjectRagSettings()

        with pytest.raises(FrozenInstanceError):
            settings.enabled = True

    def test_a_k_of_zero_is_refused(self):
        """There is no such thing as the zeroth nearest chunk."""
        with pytest.raises(ValueError, match="tool_top_k must be at least 1"):
            ProjectRagSettings(tool_top_k=0)

    def test_engine_settings_that_are_not_the_engines_are_refused(self):
        """The seam between the two halves is a type, not a convention."""
        with pytest.raises(ValueError, match="engine must be a RAG.Settings"):
            ProjectRagSettings(engine={"chunk_chars": 1000})

    def test_the_same_settings_can_point_at_another_project(self):
        """A caller with a project of its own does not rebuild the settings."""
        settings = ProjectRagSettings(enabled=True).engine_at(Path("/tmp/other"))

        assert settings.root == Path("/tmp/other")
        assert settings.enabled is True
