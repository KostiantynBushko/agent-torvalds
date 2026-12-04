r"""
The state of the agent between the runs — ``~/.local/state/torvalds/state.json``.

The configuration file holds what the operator **sets**; the state file
holds what the last run **left behind**.  The two are not the same
thing, and they do not live in the same place:

    ~/.config/torvalds/config.toml      what the operator configured
    ~/.local/state/torvalds/state.json   what the last run left behind

The distinction is the one the XDG standard draws.  A *config* file is
written by a human, it is worth a comment, and it is read when the
agent starts.  A *state* file is written by the agent, it changes while
the agent runs, and it is a snapshot of a moment.  A state written into
the configuration file would put the agent's hand on a file the
operator owns — and that file is **edited**, not rewritten, so that the
comments of the operator survive.

The state file is **JSON**, and it is not a compromise: the file of the
operator is TOML because a human writes it, and the file of the agent
is JSON because ``json`` is in the standard library and the agent
writes it on every change.

**A project may have a state of its own.**  The folder the agent keeps
under the root of a project — ``.torvalds/`` — holds the skills of the
project already, and it holds the state of the project next to them:

    <project>/.torvalds/state.json

The file of the project **overrides** the global file, **per key**: the
keys it does not carry fall back to the global file, and a key it
carries as ``null`` is *unset* — it falls back to the built-in default
and not to the global file.

**The file of the project is opt-in.**  The agent writes into it when
it is there, and it **never creates it**: a file that the agent writes
into a repository on its own is a file that appears in a working tree
nobody asked for.  A repository that wants a state of its own has the
file of its own state.

Where the agent writes is the file that wins the override: the file of
the project when it is there, the global file otherwise.  The file that
wins has to be the file that is kept current — otherwise the operator
hides a pane inside a project, the change is written into the global
file, the file of the project shadows it, and the change is lost in the
shadow of a file the operator cannot see.

Only the keys that **changed** are written.  A value that was inherited
from the global file is not copied into the file of the project: the
moment it is copied there, it shadows the global file, and a change of
the global file stops reaching the project.

The rules the module keeps are the rules the configuration file keeps:
a file that is not there is not an error, a file that cannot be read is
a warning and not a failed boot, a write is atomic, and a write that
fails is a warning.

Category: Infrastructure / Configuration
Retriever Keywords: state, state file, session, persistence, json, xdg,
                    local state, project state, between the runs
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Set

__all__ = [
    "APP_DIR_NAME",
    "Effective",
    "METADATA_KEYS",
    "PROJECT_STATE_RELATIVE",
    "SCHEMA_VERSION",
    "Source",
    "STATE_FILENAME",
    "STATE_HOME_ENV",
    "STATE_PATH_ENV",
    "State",
    "default_state_dir",
    "default_state_path",
    "project_state_path",
]


# ---------------------------------------------------------------------------
# The location
# ---------------------------------------------------------------------------

#: The XDG variable that holds the root of the user's state.
#:
#: It is honoured on **every** platform, not only on the ones the XDG
#: Base Directory standard speaks for.  It is an explicit choice of the
#: operator, and it is the way the tests point the agent at a
#: temporary directory on any system.
STATE_HOME_ENV = "XDG_STATE_HOME"

#: The Windows variable that holds the per-user application data that
#: is **not** roaming: the state of a program belongs to the machine,
#: and not to the profile that walks between them.
WINDOWS_LOCAL_APP_DATA_ENV = "LOCALAPPDATA"

#: The macOS directory that holds the application data.
MACOS_APP_SUPPORT_DIR = "~/Library/Application Support"

#: The Windows directory that holds the state, when
#: ``%LOCALAPPDATA%`` is not set.
WINDOWS_LOCAL_APP_DATA_FALLBACK = "~/AppData/Local"

#: The name of the application's directory inside it.
APP_DIR_NAME = "torvalds"

#: The name of the state file.
STATE_FILENAME = "state.json"

#: The environment variable that points at another state file.
#:
#: It exists for the tests, for a second installation, and for the
#: operator who keeps the state of several machines in one place.
STATE_PATH_ENV = "TORVALDS_STATE_FILE"

#: The folder the agent keeps under the root of a project.
#:
#: It is the same folder the skills of the project live in — the
#: constant is written down here instead of being imported, because
#: ``project_manager`` pulls the whole agent framework in with it,
#: and this module is imported by the tests and by the TUI alike.
AGENT_PROJECT_DIRNAME = ".torvalds"

#: The path of the state of a project, relative to its root.
PROJECT_STATE_RELATIVE = f"{AGENT_PROJECT_DIRNAME}/{STATE_FILENAME}"

#: The version of the shape of the file.
#:
#: It is the anchor of the migrations to come: a file of a newer shape
#: is read by the keys it carries, and the keys the agent does not know
#: are ignored.
SCHEMA_VERSION = 1

#: The keys of the file that describe the file, and not the state.
METADATA_KEYS = ("schema_version", "updated_at")


def default_state_dir(environ: Optional[Mapping[str, str]] = None) -> Path:
    """The directory that holds the state file.

    The directory follows the convention of the platform the agent runs
    on:

    | | |
    |---|---|
    | **Windows** | ``%LOCALAPPDATA%\\torvalds`` |
    | **macOS** | ``~/Library/Application Support/torvalds`` |
    | **Linux and the BSDs** | ``$XDG_STATE_HOME/torvalds``, or ``~/.local/state/torvalds`` |

    ``$XDG_STATE_HOME`` is honoured on **every** platform when it is
    set: it is an explicit choice of the operator, and it beats the
    convention of the system.  The rule is the one the configuration
    file already follows with ``$XDG_CONFIG_HOME``.

    Args:
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The directory that holds the state file.
    """
    env = os.environ if environ is None else environ

    # -- the explicit choice, on any platform ---------------------------
    explicit = (env.get(STATE_HOME_ENV) or "").strip()
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.is_absolute():
            return candidate / APP_DIR_NAME
        # A relative path is **invalid**: it would make the state of the
        # agent depend on the directory it was started in.

    # -- the convention of the platform ---------------------------------
    if sys.platform == "win32":
        local_app_data = (env.get(WINDOWS_LOCAL_APP_DATA_ENV) or "").strip()
        if local_app_data:
            candidate = Path(local_app_data).expanduser()
            if candidate.is_absolute():
                return candidate / APP_DIR_NAME
        return (
            Path(WINDOWS_LOCAL_APP_DATA_FALLBACK).expanduser() / APP_DIR_NAME
        )

    if sys.platform == "darwin":
        return Path(MACOS_APP_SUPPORT_DIR).expanduser() / APP_DIR_NAME

    return Path("~/.local/state").expanduser() / APP_DIR_NAME


def default_state_path(environ: Optional[Mapping[str, str]] = None) -> Path:
    """The path of the global state file.

    ``$TORVALDS_STATE_FILE`` when it is set, and the location of the
    platform otherwise.
    """
    env = os.environ if environ is None else environ
    raw = (env.get(STATE_PATH_ENV) or "").strip()
    if raw:
        return Path(raw).expanduser()
    return default_state_dir(env) / STATE_FILENAME


def project_state_path(root: Path | str) -> Path:
    """The path of the state file of a project.

    The file lives in the folder the agent keeps under the root of the
    project — ``.torvalds/`` — beside the skills of the project.

    Args:
        root: The root of the project.

    Returns:
        The path of the file.  It does not have to exist.
    """
    return Path(root).expanduser() / AGENT_PROJECT_DIRNAME / STATE_FILENAME


# ---------------------------------------------------------------------------
# The sources
# ---------------------------------------------------------------------------

class Source:
    """Where a value of the state came from.

    The names are the ones the ``\\state`` command prints, so that the
    operator reads the same words the log writes.
    """

    STATE_FILE = "state file"
    PROJECT_STATE_FILE = "project state file"
    DEFAULT = "default"

    @staticmethod
    def state_file(path: Path) -> str:
        return f"state file {path}"

    @staticmethod
    def project_state_file(path: Path) -> str:
        return f"project state file {path}"

    @staticmethod
    def short(source: str) -> str:
        """The name of a source, without the path.

        The table of the ``\\state`` command has a column that says
        where every key came from, and the paths of the files have a
        column of their own.  The first one says it in one word.

        Args:
            source: The source of a value -- ``state file <path>``.

        Returns:
            The name of the source -- ``the global file``, ``the
            project file`` or ``the default``.
        """
        if source.startswith(Source.PROJECT_STATE_FILE):
            return "the project file"
        if source.startswith(Source.STATE_FILE):
            return "the global file"
        return "the default"


# ---------------------------------------------------------------------------
# The values
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Effective:
    """One value of the state, and where it came from."""

    key: str
    value: Any
    source: str


# ---------------------------------------------------------------------------
# The document
# ---------------------------------------------------------------------------

def _flatten(data: Mapping[str, Any], prefix: str = "") -> Dict[str, Any]:
    """The document as flat keys — ``{"ui": {"a": 1}}`` becomes
    ``{"ui.a": 1}``.

    The keys of the state are dotted, the way the keys of the
    configuration are: ``ui.sidebar_view`` is the value of the table
    ``ui`` in the file.
    """
    flat: Dict[str, Any] = {}
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(_flatten(value, f"{path}."))
        else:
            flat[path] = value
    return flat


def _unflatten(flat: Mapping[str, Any]) -> Dict[str, Any]:
    """The flat keys as a document — the inverse of :func:`_flatten`.

    A key that is a table in one file and a value in another is a
    contradiction that no document can hold: the deeper key wins, and
    the shallower one is dropped.  It cannot happen in a file that was
    written by the agent, and it is a hand-written file that has to
    make up its mind.
    """
    document: Dict[str, Any] = {}
    for path in sorted(flat, key=lambda item: (item.count("."), item)):
        parts = path.split(".")
        node = document
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = flat[path]
    return document


def _read_json(path: Path) -> tuple[Dict[str, Any], bool]:
    """Read a JSON document — and say whether it could be read.

    Args:
        path: The file to read.

    Returns:
        The document, and whether the file could be read.  A file that
        is not there is an empty document and **not** a failure: it is
        the normal state of a fresh installation.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, True
    except OSError:
        return {}, False

    try:
        data = json.loads(text)
    except ValueError:
        return {}, False

    if not isinstance(data, dict):
        return {}, False

    return data, True


def _write_json(path: Path, document: Mapping[str, Any]) -> None:
    """Write a JSON document, atomically, and keep it private.

    The file is written **beside** the old one and moved over it, so a
    crash in the middle cannot leave a half-written file where the
    state was.  The mode is ``0600`` at creation: the state carries the
    paths of the projects of the operator, and it belongs to the
    operator alone.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"

    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(path.parent),
        prefix=path.name + ".",
        suffix=".tmp",
        delete=False,
    )
    try:
        with handle:
            handle.write(text)
        os.chmod(handle.name, 0o600)
        os.replace(handle.name, path)
    except BaseException:
        # A half-written file is worse than no file.
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def _now() -> str:
    """The timestamp of the file, in the form a human reads."""
    moment = datetime.now(timezone.utc).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# The state
# ---------------------------------------------------------------------------

class State:
    """The state of the agent: the file of the last run, and the file
    of the project.

    The two files are read **once**, when the object is created.  A
    file that is absent is not an error — that is the normal state of a
    fresh installation.  A file that cannot be read is a **warning**:
    the defaults are used, and the operator is told why.

    Args:
        path: The global state file.  The location of the platform when
            it is omitted.
        project_root: The root of the project the agent works in.  The
            state of the project is the file under ``.torvalds/`` of it,
            when it is there.
        environ: The environment to read.  Defaults to ``os.environ``.
    """

    def __init__(
        self,
        path: Optional[Path | str] = None,
        project_root: Optional[Path | str] = None,
        environ: Optional[Mapping[str, str]] = None,
    ) -> None:
        self.environ = os.environ if environ is None else environ

        #: The global state file.
        self.path = (
            Path(path).expanduser()
            if path is not None
            else default_state_path(self.environ)
        )

        #: The state file of the project, when there is a project.
        self.project_path: Optional[Path] = (
            project_state_path(project_root)
            if project_root is not None
            else None
        )

        #: The problems found in the files.  They are reported, never
        #: fatal.
        self.problems: list[str] = []

        #: Whether the global file is there.
        self.present: bool = False

        #: Whether the file of the project is there.
        self.project_present: bool = False

        self._global: Dict[str, Any] = {}
        self._project: Dict[str, Any] = {}
        self._merged: Dict[str, Any] = {}
        self._sources: Dict[str, str] = {}
        self._dirty: Dict[str, Any] = {}

        #: The keys that are to be forgotten, and the files that carry
        #: them.  A key is removed from **every** file that carries it:
        #: the operator asks the agent to stop remembering a thing, and
        #: the agent stops — whichever file remembered it.
        self._forgotten: Dict[str, Set[Path]] = {}

        #: Whether the file of the project may be written.  A file
        #: that could not be read is the operator's, and it is left
        #: as it is.
        self._project_writable: bool = False

        #: The problems that were already reported.  A problem is
        #: reported **once**.
        self._reported: set[str] = set()

        self._load()

    # -- the files --------------------------------------------------------

    def _load(self) -> None:
        """Read the two files, and merge them."""
        self._global, global_ok = self._read_document(
            self.path, Source.STATE_FILE
        )
        self.present = self.path.is_file()

        if self.project_path is not None:
            self._project, project_ok = self._read_document(
                self.project_path, Source.PROJECT_STATE_FILE
            )
            self.project_present = self.project_path.is_file()
            #: The file of the project is written only when it could be
            #: read.  A file that is broken is the operator's, and it is
            #: left as it is.
            self._project_writable = project_ok
        else:
            self._project_writable = False

        self._merge()

    def _read_document(
        self,
        path: Path,
        label: str,
    ) -> tuple[Dict[str, Any], bool]:
        """Read one file of the state, and report what is wrong with it."""
        document, ok = _read_json(path)

        if ok:
            return document, True

        if not path.exists():
            # The file is not there.  It is not a problem: it is the
            # normal state of a fresh installation.
            return {}, True

        self._problem(
            f"the {label} {path} could not be read — the defaults are used"
        )
        return {}, False

    def _problem(self, message: str) -> None:
        """Report a problem — once."""
        if message in self._reported:
            return
        self._reported.add(message)
        self.problems.append(message)

    def _merge(self) -> None:
        """The global file, overridden by the file of the project.

        The override is **per key**: the keys the file of the project
        does not carry fall back to the global file.  A key it carries
        as ``null`` is *unset* — it falls back to the built-in default
        and not to the global file.
        """
        merged: Dict[str, Any] = {}
        sources: Dict[str, str] = {}

        for path, value in _flatten(self._global).items():
            merged[path] = value
            sources[path] = Source.state_file(self.path)

        if self.project_path is not None:
            for path, value in _flatten(self._project).items():
                merged[path] = value
                sources[path] = Source.project_state_file(self.project_path)

        self._merged = merged
        self._sources = sources

    # -- the values -------------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        """The value of a key of the state.

        Args:
            key: The dotted name of the key — ``ui.sidebar_view``.
            default: The value used when the state carries none.

        Returns:
            The value that is in force.
        """
        value = self._merged.get(key)
        if value is None:
            return default
        return value

    def source(self, key: str) -> str:
        """Where the value of a key came from."""
        return self._sources.get(key, Source.DEFAULT)

    def effective(self) -> list[Effective]:
        """Every value of the state, with where it came from.

        The keys that describe the file — its version and the moment it
        was written — are not values of the state, and they are not
        listed.
        """
        rows: list[Effective] = []
        for key in sorted(self._merged):
            if key in METADATA_KEYS:
                continue
            rows.append(
                Effective(
                    key=key,
                    value=self._merged.get(key),
                    source=self._sources.get(key, Source.DEFAULT),
                )
            )
        return rows

    # -- the changes ------------------------------------------------------

    def set(self, key: str, value: Any) -> None:
        """Record a change of a key.

        The change is **not** written here: it is written by
        :meth:`save`, and only the keys that changed are written.  A
        value that was inherited from the global file is never copied
        into the file of the project.

        Args:
            key: The dotted name of the key — ``ui.sidebar_view``.
            value: The value the key carries now.
        """
        self._merged[key] = value
        self._dirty[key] = value

    @property
    def dirty(self) -> Dict[str, Any]:
        """The keys that changed and are not written yet."""
        return dict(self._dirty)

    def forget(self, key: str) -> bool:
        """Forget one key.

        The key is removed from **every** file that carries it, and the
        layer below shows through again: a project that forgets
        ``ui.sidebar_view`` falls back to the global file, and a global
        file that forgets it falls back to the default.

        The removal is **not** written here: it is written by
        :meth:`save`, the way a change is.

        The keys that describe the file — its version and the moment it
        was written — are not values of the state, and they are never
        forgotten.

        Args:
            key: The dotted name of the key — ``ui.sidebar_view``.

        Returns:
            True when a file carried the key, and False when nothing
            carried it.
        """
        if key in METADATA_KEYS:
            return False

        paths: Set[Path] = set()
        for path, document in (
            (self.path, self._global),
            (self.project_path, self._project),
        ):
            if path is None:
                continue
            if key in _flatten(document):
                paths.add(path)

        if not paths:
            return False

        self._forgotten.setdefault(key, set()).update(paths)
        return True

    def forget_all(self) -> list[str]:
        """Forget every key that a file carries.

        The keys that describe the file survive: they say what the file
        is, and not what it remembers.

        Returns:
            The keys that were forgotten, in the order they were read.
        """
        forgotten: list[str] = []
        for path, document in (
            (self.path, self._global),
            (self.project_path, self._project),
        ):
            if path is None:
                continue
            for key in _flatten(document):
                if key in METADATA_KEYS:
                    continue
                if self.forget(key) and key not in forgotten:
                    forgotten.append(key)
        return forgotten

    @property
    def target(self) -> Path:
        """The file that :meth:`save` writes.

        It is the file of the project when it is there and it could be
        read, and the global file otherwise.  The file of the project
        is **never created**: it is written when it is there, and it is
        left alone when it is not.
        """
        if (
            self.project_path is not None
            and self.project_present
            and self._project_writable
        ):
            return self.project_path
        return self.path

    def save(self) -> Optional[str]:
        """Write the changed keys into the file that is in force.

        The file is read again right before it is written, and only the
        keys that changed are patched into it: the keys of somebody else
        survive, and a value that was inherited from the global file is
        not copied into the file of the project.

        The keys that were forgotten are removed from the files that
        carried them.  A file is written **at most once**, even when it
        carries a change and a removal at the same time.

        Nothing here is fatal.  A file that cannot be written is a
        **problem**, and the agent boots.

        Returns:
            The problem, when there was one.  ``None`` when the state
            was written, or when there was nothing to write.
        """
        removals: Dict[Path, Set[str]] = {}
        for key, paths in self._forgotten.items():
            for path in paths:
                removals.setdefault(path, set()).add(key)

        changes: Dict[Path, Dict[str, Any]] = {}
        if self._dirty:
            changes.setdefault(self.target, {}).update(self._dirty)

        if not removals and not changes:
            return None

        for path in sorted(set(removals) | set(changes), key=str):
            problem = self._write_file(
                path,
                changes.get(path, {}),
                removals.get(path, set()),
            )
            if problem:
                return problem

        # The files carry the values now, and the merge is the merge of
        # the files.
        self._merge()
        self._dirty.clear()
        self._forgotten.clear()
        return None

    def _write_file(
        self,
        path: Path,
        changes: Dict[str, Any],
        removals: Set[str],
    ) -> Optional[str]:
        """Write one file of the state.

        The file is read again right before it is written: another agent
        may have written it since the state was read, and its keys are
        not the agent's to lose.

        Args:
            path: The file to write.
            changes: The keys that are written.
            removals: The keys that are removed.

        Returns:
            The problem, when there was one.
        """
        document, ok = _read_json(path)
        if not ok:
            problem = (
                f"the state file {path} could not be read — the state "
                f"was not written"
            )
            self._problem(problem)
            return problem

        flat = dict(_flatten(document))
        for key in removals:
            flat.pop(key, None)
        flat.update(changes)
        flat["schema_version"] = SCHEMA_VERSION
        flat["updated_at"] = _now()

        try:
            _write_json(path, _unflatten(flat))
        except OSError as exc:
            problem = f"the state file {path} could not be written ({exc})"
            self._problem(problem)
            return problem

        if path == self.project_path:
            self._project = _unflatten(flat)
            self.project_present = True
        else:
            self._global = _unflatten(flat)
            self.present = True

        return None
