"""
The logging of the third-party libraries.

The agent is not the only one that writes to the log.  ``markdown-it-py``
— the parser that ``rich`` uses to render the markdown of the document
pane — writes a DEBUG line for **every block rule it tries**, and the
TUI renders the document pane on every frame, so the log was almost
nothing but those lines: 759,598 of 776,554 lines in the report of the
operator, and a rotation of the log every minute.

``httpx`` — the HTTP client under ``ollama`` — writes one INFO line for
every request, and the agent makes a request for every call to the
model.  That line is in the log at the **default** level, with no flag
asked for.

Neither library offers a switch of its own: ``markdown-it-py`` has no
environment variable, no option and no setting that turns its logging
off, and the same is true of ``httpx``.  The lever is the **logging
hierarchy of the standard library**: a logger that is not given a level
of its own inherits the level of its parent, so the level of the
**package** is the level of every module of it.

    logging.getLogger("markdown_it").setLevel(logging.WARNING)

One call covers the twelve modules of the parser — and the ones a later
version of the library may add — without a list of names to keep in
step with the library.

The level is **capped by the level of the root logger**: the libraries
never speak louder than the agent itself.  The cap matters because the
level of a parent does not filter the records that reach it — a record
is filtered by the level of the logger that **emitted** it, and by the
level of the **handler** that writes it.  A third-party logger left at
WARNING would print its warnings under ``--log-level ERROR``.

The level is a **setting of the configuration file**
(``logging.third_party_level``), so the operator can turn the trace of
a library back on when that library is the thing being debugged.

Category: Infrastructure / Logging
Retriever Keywords: logging, third party, markdown_it, httpx, httpcore,
                    parser, noise, level, cap, quiet, hierarchy
"""

from __future__ import annotations

import logging
from typing import Optional

from components.config import config

__all__ = [
    "THIRD_PARTY_LOGGERS",
    "quiet_third_party_loggers",
]


#: The third-party logger trees that are lowered.
#:
#: The names are the **packages**, not the modules of the packages: the
#: level of a package is inherited by every module under it, so one call
#: covers the twelve modules of the parser — and the ones a later
#: version of the library may add.
#:
#: ``llama_index`` is **not** in the list.  Its loggers describe the
#: workflow of the agent itself, and they are what the operator reads
#: when the agent misbehaves.
THIRD_PARTY_LOGGERS = ("markdown_it", "httpx", "httpcore")


def _configured_level() -> int:
    """The level the configuration file asks the third-party loggers for.

    Returns:
        The level as a number of the ``logging`` module.
    """
    name = config.get("logging.third_party_level")
    return getattr(logging, str(name).upper(), logging.WARNING)


def quiet_third_party_loggers(level: Optional[int] = None) -> None:
    """Lower the level of the third-party loggers that are not the history.

    The root logger keeps the level the operator asked for: the debug of
    the agent is still written, and the debug of the parser is not.

    The level of the third-party loggers is **capped by the level of the
    root logger** — the libraries never speak louder than the agent
    itself.  The cap is not a nicety: the level of a parent does not
    filter the records that reach it, so a third-party logger left at
    WARNING would print its warnings under ``--log-level ERROR``.

    The call is **idempotent** — it is made by every call of
    ``configure_logging()``, and that function is called twice in each
    orchestrator.

    Args:
        level: The level the third-party loggers are lowered to.  When
            it is ``None``, the configuration file decides.
    """
    if level is None:
        level = _configured_level()

    root_level = logging.getLogger().level
    effective = max(root_level, level)

    for name in THIRD_PARTY_LOGGERS:
        logging.getLogger(name).setLevel(effective)
