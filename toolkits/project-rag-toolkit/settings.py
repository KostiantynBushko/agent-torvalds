"""The settings of the agent for the RAG of its project.

This is the **agent-facing** half of the configuration.  The engine of the
retrieval, :mod:`RAG`, reads ``TORVALDS_RAG_*`` and knows nothing about the
agent; this module adds the two switches that are about the agent's wiring and
not about the retrieval:

| field | env | default | meaning |
|---|---|---|---|
| ``enabled`` | ``TORVALDS_PROJECT_INDEX`` | ``false`` | whether the agent is given the RAG at all |
| ``warm`` | ``TORVALDS_PROJECT_INDEX_WARM`` | ``true`` | whether an existing index is rebuilt incrementally when the agent starts |
| ``tool_top_k`` | — (a constant of the tool) | ``3`` | how many chunks ``search_project`` returns when the model does not say |

Everything else — the chunk size, the overlap, the exclusions, the index
directory, the embedder, the model, the address — is the engine's own setting
and is read by ``RAG.Settings.from_env``.  There is one vocabulary per layer
and no variable is read twice.

**The index is off by default**, and that is a decision, not a hesitation: it
is the only part of the agent that needs a build, and a first run that spends
six thousand embedding calls without being asked is a first run that looks
broken.  An operator who wants the RAG sets the variable and builds the index.

Frozen, like every settings object of this project: a settings object a caller
can change halfway is a behaviour that cannot be reproduced.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Mapping

from RAG import Settings as EngineSettings

#: How many chunks ``search_project`` returns when the model does not say.
#:
#: Three, because three chunks of 1,000 characters are ~750 tokens and five are
#: ~1,250 — the tool is paid per call, and the model can ask for more.
TOOL_TOP_K = 3


def _boolean(name: str, value: object) -> bool:
    """Return *value* as a flag, or raise naming the variable that carried it.

    Args:
        name: The variable, for the message.
        value: What the environment said.

    Returns:
        The flag.

    Raises:
        ValueError: The value is not one of the words a flag may be written
            with.
    """
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    raise ValueError(f"{name} must be true or false, not {value!r}")


@dataclass(frozen=True)
class ProjectRagSettings:
    """What the agent is told about its own retrieval, in one immutable object.

    Attributes:
        enabled: Whether the agent is given ``search_project`` at all.
        warm: Whether an index that already exists is rebuilt incrementally
            when the agent starts.  It never builds the **first** index.
        tool_top_k: How many chunks the tool returns when the model does not
            say how many.
        engine: The settings of :mod:`RAG` — the chunk size, the embedder, the
            index directory and the rest.
    """

    enabled: bool = False
    warm: bool = True
    tool_top_k: int = TOOL_TOP_K
    engine: EngineSettings = field(default_factory=EngineSettings)

    def __post_init__(self) -> None:
        """Check the settings before the agent is given a tool built on them.

        Raises:
            ValueError: A number is out of range, or the engine settings are
                not the engine's.
        """
        if not isinstance(self.engine, EngineSettings):
            raise ValueError(
                f"engine must be a RAG.Settings, not {type(self.engine).__name__}"
            )
        if self.tool_top_k < 1:
            raise ValueError(f"tool_top_k must be at least 1, not {self.tool_top_k}")

    @classmethod
    def from_env(
        cls,
        *,
        root: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> ProjectRagSettings:
        """Read the settings of the environment, in one place.

        Args:
            root: The project the agent is working in, when the caller has one.
            env: The mapping to read instead of ``os.environ`` — the seam the
                tests use, so that the suite never depends on the variables of
                the machine it runs on.

        Returns:
            The settings.

        Raises:
            ValueError: A variable carries something this module, or the
                engine, cannot use.
        """
        source = os.environ if env is None else env
        return cls(
            enabled=_boolean(
                "TORVALDS_PROJECT_INDEX", source.get("TORVALDS_PROJECT_INDEX", "false")
            ),
            warm=_boolean(
                "TORVALDS_PROJECT_INDEX_WARM",
                source.get("TORVALDS_PROJECT_INDEX_WARM", "true"),
            ),
            engine=EngineSettings.from_env(root=root, env=source),
        )

    @property
    def root(self) -> Path:
        """Return the project the agent indexes — the engine's root."""
        return self.engine.root

    @property
    def index_dir(self) -> str:
        """Return the directory of the index, relative to the root."""
        return self.engine.index_dir

    def engine_at(self, root: Path) -> ProjectRagSettings:
        """Return these settings pointed at another project.

        Args:
            root: The project to index.

        Returns:
            The same settings, with the engine's root replaced.
        """
        return replace(self, engine=replace(self.engine, root=Path(root)))
