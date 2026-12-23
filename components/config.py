r"""
The configuration file — ``~/.config/torvalds/config.toml``.

The agent had **forty-five environment variables** and no file.  A shell
profile is a poor home for forty-five settings: it is loaded into every
shell, it is shared with every other program, and it cannot hold a comment
that explains what a value is for.  The operator asked for a config file
on 2026-10-29:

> *"we do not have a torvalds config file let say i=under ~/.config folder
> but I would like to introduce such folder with name 'torvalds' and under
> this folder we can have a config"*

The location follows the convention of the platform the agent runs on:

    Linux and the BSDs   ~/.config/torvalds/config.toml
    macOS                ~/Library/Application Support/torvalds/config.toml
    Windows              %APPDATA%\torvalds\config.toml

``$XDG_CONFIG_HOME`` is honoured on **every** platform when it is set —
it is an explicit choice by the operator.

Only the configuration file moves to the convention of the platform.  The
**data does not move** — it completes the triad the project already
keeps, and it stays where it is on every system:

    ~/.torvalds/chat_manager.db         what the agent produced
    ~/.torvalds/logs/                   what the agent produced
    ~/.cache/torvalds/agent_cache.json  what the agent produced

Moving those would break the sessions, the logs and the cache of
everybody who already has one.

The **precedence chain** is the one the project already uses — the flag
beats the environment variable — with the file inserted underneath:

    flag  >  environment variable  >  config file  >  built-in default

The file sits **below** the environment variables on purpose.  Every
operator who has been running this agent has environment variables in
their shell profile, and a config file that outranked them would change
the behaviour of every one of them the moment they upgraded — a different
model, a different host, silently.  With the file underneath, nothing
changes for anybody who has no file, the environment variables keep
winning for those who have both, and the file becomes the "set it once,
in one place" layer.

The file is **optional**.  The agent boots exactly as it did before when
there is no file, and a file that cannot be read is a **warning**, not a
failed boot.

**Everything the file contributes reports where it came from.**  Four
layers without provenance is a debugging nightmare — "why is my model X?"
must have an answer.  ``\\config`` prints the effective configuration with
the source of every value, the way the context window already reports its
own source.

The format is **TOML**: ``tomllib`` is in the standard library since
Python 3.11, so it costs no dependency, and a syntax error is a hard
error with a line number — YAML, by contrast, turns a malformed document
into ``None`` and has the Norway problem.

Category: Infrastructure / Configuration
Retriever Keywords: config, configuration, config file, toml, xdg, settings,
                    environment variables, precedence, configuration file
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

__all__ = [
    "APP_DIR_NAME",
    "CONFIG_FILENAME",
    "CONFIG_PATH_ENV",
    "Config",
    "Effective",
    "Setting",
    "SETTINGS",
    "Source",
    "default_config_dir",
    "default_config_path",
]


# ---------------------------------------------------------------------------
# The location
# ---------------------------------------------------------------------------

#: The XDG variable that holds the root of the user's configuration.
#:
#: It is honoured on **every** platform, not only on the ones the XDG
#: Base Directory standard speaks for.  It is an explicit choice by the
#: operator, and it is how the tests point the agent at a temporary
#: directory on any system.
CONFIG_HOME_ENV = "XDG_CONFIG_HOME"

#: The Windows variable that holds the per-user application data.
#: ``C:\Users\<user>\AppData\Roaming`` on a normal installation.
WINDOWS_APP_DATA_ENV = "APPDATA"

#: The macOS directory that holds the application data.
MACOS_APP_SUPPORT_DIR = "~/Library/Application Support"

#: The Windows directory that holds the application data, when
#: ``%APPDATA%`` is not set.
WINDOWS_APP_DATA_FALLBACK = "~/AppData/Roaming"

#: The name of the application's directory inside it.
APP_DIR_NAME = "torvalds"

#: The name of the configuration file.
CONFIG_FILENAME = "config.toml"

#: The environment variable that points at another configuration file.
#: It exists for the tests, for a second installation, and for the
#: operator who keeps the configuration of several machines in one place.
CONFIG_PATH_ENV = "TORVALDS_CONFIG"


def default_config_dir(environ: Optional[Mapping[str, str]] = None) -> Path:
    """The directory that holds the configuration file.

    The directory follows the convention of the platform the agent runs
    on:

    | | |
    |---|---|
    | **Windows** | ``%APPDATA%\\torvalds`` — ``C:\\Users\\<user>\\AppData\\Roaming\\torvalds`` |
    | **macOS** | ``~/Library/Application Support/torvalds`` |
    | **Linux and the BSDs** | ``$XDG_CONFIG_HOME/torvalds``, or ``~/.config/torvalds`` |

    ``$XDG_CONFIG_HOME`` is honoured on **every** platform when it is
    set: it is an explicit choice by the operator, and it beats the
    convention of the system.

    The file is **named** the same everywhere — ``config.toml`` — so the
    documentation of the project describes one file, and the operator
    who moves between the three systems finds it in the place the system
    expects.

    Args:
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The directory that holds the configuration file.
    """
    env = os.environ if environ is None else environ

    # -- the explicit choice, on any platform ---------------------------
    explicit = (env.get(CONFIG_HOME_ENV) or "").strip()
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.is_absolute():
            return candidate / APP_DIR_NAME
        # A relative path is **invalid**: the XDG standard says so, and a
        # relative path would make the configuration of the agent depend
        # on the directory it was started in.

    # -- the convention of the platform ---------------------------------
    if sys.platform == "win32":
        app_data = (env.get(WINDOWS_APP_DATA_ENV) or "").strip()
        if app_data:
            candidate = Path(app_data).expanduser()
            if candidate.is_absolute():
                return candidate / APP_DIR_NAME
        return Path(WINDOWS_APP_DATA_FALLBACK).expanduser() / APP_DIR_NAME

    if sys.platform == "darwin":
        return Path(MACOS_APP_SUPPORT_DIR).expanduser() / APP_DIR_NAME

    return Path("~/.config").expanduser() / APP_DIR_NAME


def default_config_path(environ: Optional[Mapping[str, str]] = None) -> Path:
    """The path of the configuration file.

    ``$TORVALDS_CONFIG`` when it is set, and the XDG location otherwise.
    """
    env = os.environ if environ is None else environ
    raw = (env.get(CONFIG_PATH_ENV) or "").strip()
    if raw:
        return Path(raw).expanduser()
    return default_config_dir(env) / CONFIG_FILENAME


def _edit_setting(text: str, setting: Setting, value: Any) -> str:
    """The text of the file with the setting written into it.

    The file is **edited**, not rewritten: the comments of the operator,
    the order of the settings and everything that is not this setting
    are left exactly as they were.

    Three cases, in this order:

    1. the setting is **in** the file — the line is replaced;
    2. the setting is in the file but **commented out** — the line is
       uncommented and the value is written into it.  That is where the
       template leaves every setting;
    3. the setting is not in the file at all — it is added to its
       section, and the section is created when it is not there either.

    Args:
        text: The text of the file.
        setting: The setting to write.
        value: The value to write.

    Returns:
        The new text of the file.
    """
    rendered = f"{setting.option} = {_render_toml(value, setting.kind)}"
    lines = text.splitlines(keepends=True)

    section_start: Optional[int] = None
    section_end: Optional[int] = None
    option_line: Optional[int] = None

    current: Optional[str] = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if current == setting.section and section_end is None:
                section_end = index
            current = stripped[1:-1].strip()
            if current == setting.section and section_start is None:
                section_start = index
            continue
        if current != setting.section:
            continue
        for pattern in (_ACTIVE_OPTION, _COMMENTED_OPTION):
            match = pattern.match(line)
            if match and match.group("option") == setting.option:
                option_line = index
                break
        if option_line is not None:
            break

    # 1. and 2. — the setting is there, commented or not.
    if option_line is not None:
        lines[option_line] = rendered + "\n"
        return "".join(lines)

    # 3. — the setting is not in the file.
    if section_start is None:
        # The section is not there either: add both at the end.
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        while lines and not lines[-1].strip():
            lines.pop()
        lines.append("")
        lines.append(f"[{setting.section}]")
        lines.append(rendered)
        lines.append("")
        return "".join(lines)

    # The section is there: the setting goes at the end of it, before
    # the blank line that separates it from the next section.
    if section_end is None:
        section_end = len(lines)
    insert_at = section_end
    while insert_at > section_start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, rendered + "\n")
    return "".join(lines)


# ---------------------------------------------------------------------------
# The sources
# ---------------------------------------------------------------------------

class Source:
    """Where a value came from.

    The names are the ones the ``\\config`` command prints, so that the
    operator reads the same words the log writes.
    """

    FLAG = "flag"
    ENVIRONMENT = "environment variable"
    FILE = "config file"
    DEFAULT = "default"

    @staticmethod
    def environment(var: str) -> str:
        return f"environment variable {var}"

    @staticmethod
    def file(path: Path) -> str:
        return f"config file {path}"


# ---------------------------------------------------------------------------
# The settings
# ---------------------------------------------------------------------------

#: The kinds of value a setting can hold.
KIND_STRING = "string"
KIND_INTEGER = "integer"
KIND_BOOLEAN = "boolean"
KIND_RAW = "raw"


@dataclass(frozen=True)
class Setting:
    """One setting of the agent: where it is written, and what it means.

    Attributes:
        key: The dotted name, and the path inside the TOML file —
            ``llm.model`` is ``[llm] model = ...``.
        env_var: The environment variable that overrides the file, or
            ``None`` when the setting has none.
        default: The value used when neither the variable nor the file
            carries it.
        kind: How the value is coerced.  ``raw`` hands the value over
            untouched, for the settings whose validation belongs to the
            command line parser.
        description: One line, for the template and for ``\\config``.
        example: The value shown in the template when there is no default
            — a setting that is "not set" still has to show the operator
            what it may hold.
        choices: The values the setting accepts, when it does not accept
            every value.  A value outside them is a problem, not a crash.
    """

    key: str
    env_var: Optional[str]
    default: Any
    kind: str = KIND_STRING
    description: str = ""
    example: Any = None
    choices: Optional[tuple[str, ...]] = None

    @property
    def section(self) -> str:
        """The TOML table the setting lives in."""
        return self.key.split(".", 1)[0]

    @property
    def option(self) -> str:
        """The name of the setting inside its table."""
        return self.key.split(".", 1)[1] if "." in self.key else self.key


#: Every setting the configuration file may carry.
#:
#: The defaults are the ones the agent uses today.  They are **not** all
#: the same in the two orchestrators — the classic agent allows fifty
#: iterations and the multi-window agent five hundred, and the classic
#: agent has verbose events off while the multi-window agent has them on.
#: The orchestrator therefore passes its own default where it differs, so
#: that the file cannot change what the agent does today.
SETTINGS: tuple[Setting, ...] = (
    # -- the model ------------------------------------------------------
    Setting("llm.model", "TORVALDS_MODEL",
            "richardyoung/qwen3.6-27b-abliterated:Q4_K_M", KIND_STRING,
            "The chat model."),
    Setting("llm.host", "TORVALDS_OLLAMA_HOST",
            "http://localhost:11434", KIND_STRING,
            "The Ollama endpoint that serves the chat model."),
    Setting("llm.context_length", "TORVALDS_CONTEXT_LENGTH",
            None, KIND_INTEGER,
            "The context window to assume, in tokens.",
            example=8192),
    Setting("llm.max_iterations", "TORVALDS_MAX_ITERATIONS",
            50, KIND_INTEGER,
            "How many tool-calling rounds one request may take."),
    Setting("llm.request_timeout", "TORVALDS_REQUEST_TIMEOUT",
            99999, KIND_INTEGER,
            "The timeout of one model request, in seconds."),
    Setting("llm.max_retries", "TORVALDS_MAX_RETRIES",
            2, KIND_INTEGER,
            "How many times a failed model request is sent again."),
    Setting("llm.retry_delay", "TORVALDS_RETRY_DELAY",
            2, KIND_INTEGER,
            "How long to wait before a failed model request is sent again, "
            "in seconds."),

    # -- the agent ------------------------------------------------------
    Setting("agent.top_k", "TORVALDS_SIMILARITY_TOP_K",
            8, KIND_INTEGER,
            "How many tools the retriever returns for a query."),
    Setting("agent.event_streaming", "TORVALDS_EVENT_STREAMING",
            True, KIND_BOOLEAN,
            "Stream the workflow events while the agent works."),
    Setting("agent.verbose_events", "TORVALDS_VERBOSE_EVENTS",
            False, KIND_BOOLEAN,
            "Log every event, not only the important ones."),
    Setting("agent.prompt_injection", "TORVALDS_PROMPT_INJECTION",
            True, KIND_BOOLEAN,
            "Add the tool recommendations to the system prompt."),
    Setting("agent.tool_recommendations", "TORVALDS_INCLUDE_RECOMMENDATIONS",
            True, KIND_BOOLEAN,
            "List the available tools in the system prompt."),
    Setting("agent.prompt_template", "TORVALDS_PROMPT_TEMPLATE",
            "", KIND_STRING,
            "The path of a custom system prompt template.",
            example="~/prompts/torvalds.md"),
    Setting("agent.context_guard", "TORVALDS_CONTEXT_GUARD",
            False, KIND_BOOLEAN,
            "Trim the prompt to the context window of the model."),

    # -- the skills -------------------------------------------------------
    Setting("skills.enabled", "TORVALDS_SKILLS_ENABLED",
            True, KIND_BOOLEAN,
            "Load the skills that ship with the agent, the skills of the "
            "operator and the skills of the project."),
    Setting("skills.dirs", "TORVALDS_SKILLS_DIRS",
            None, KIND_STRING,
            "Extra folders the skills are looked for in, separated by a "
            "colon.  They are added to the skills of the operator and to "
            "the skills of the project, and they lose against the local "
            "skills of the project.",
            example="~/.config/torvalds/skills:/opt/shared/skills"),
    Setting("skills.catalog_in_prompt", "TORVALDS_SKILLS_CATALOG_IN_PROMPT",
            False, KIND_BOOLEAN,
            "List the skills in the system prompt instead of on demand."),
    Setting("skills.body_token_limit", "TORVALDS_SKILLS_BODY_TOKEN_LIMIT",
            2400, KIND_INTEGER,
            "How many tokens the body of a skill may take when it is loaded."),

    # -- the web search ---------------------------------------------------
    Setting("web_search.enabled", "TORVALDS_WEB_SEARCH_ENABLED",
            True, KIND_BOOLEAN,
            "Give the agent the web search at all.  Turned off, the "
            "web_search tool does not exist, the Web category of the menu "
            "keeps only the reader, and the retriever indexes nothing of it."),
    Setting("web_search.default_limit", "TORVALDS_WEB_SEARCH_DEFAULT_LIMIT",
            10, KIND_INTEGER,
            "How many results the search keeps when the model does not say."),
    Setting("web_search.providers", "TORVALDS_WEB_SEARCH_PROVIDERS",
            None, KIND_STRING,
            "The engines the search asks, in the order their results are "
            "ranked, separated by a comma.  Left empty it asks duckduckgo "
            "and wikipedia, and adds searxng when its address is given.  "
            "The known ones are bing, duckduckgo, searxng, wikipedia and "
            "brave - bing is the other engine of the general web, and the "
            "one that answers where duckduckgo refuses - and "
            "brave answers only while TORVALDS_BRAVE_API_KEY is in the "
            "environment, because a key is not a row of this file.",
            example="duckduckgo,wikipedia"),
    Setting("web_search.searxng_url", "TORVALDS_SEARXNG_URL",
            "", KIND_STRING,
            "The base URL of a SearXNG instance.  No instance is guessed, "
            "so the engine is not asked while this is empty.",
            example="http://127.0.0.1:8888"),
    Setting("web_search.wikipedia_language", None, "en", KIND_STRING,
            "The language of Wikipedia, as a code such as \"de\"."),

    # -- the web browser ---------------------------------------------------
    Setting("web_browser.enabled", "TORVALDS_WEB_BROWSER_ENABLED",
            True, KIND_BOOLEAN,
            "Give the agent the page reader at all: web_open_page, "
            "web_follow, web_back and web_close.  With both this and "
            "web_search.enabled off, the Web category of the menu does not "
            "exist and the agent holds the tools it held before."),
    Setting("web_browser.max_chars", "TORVALDS_WEB_BROWSER_MAX_CHARS",
            8000, KIND_INTEGER,
            "The most characters of Markdown kept from one page.  Eight "
            "thousand and not the reader's forty thousand: one article is "
            "roughly ten thousand tokens, which is more than the context "
            "window this agent runs with.  The page is an excerpt, it says "
            "so, and the model may ask for more."),
    Setting("web_browser.max_targets", "TORVALDS_WEB_BROWSER_MAX_TARGETS",
            60, KIND_INTEGER,
            "The most numbered links kept from one page."),
    Setting("web_browser.max_pages", "TORVALDS_WEB_BROWSER_MAX_PAGES",
            10, KIND_INTEGER,
            "How many pages one browsing session may read.  This is what "
            "keeps a session from becoming a crawler; web_close starts a "
            "fresh one."),
    Setting("web_browser.max_depth", "TORVALDS_WEB_BROWSER_MAX_DEPTH",
            2, KIND_INTEGER,
            "How far web_follow may chain from the page that was opened.  "
            "Deeper pages are read with web_open_page, by their URL."),
    Setting("web_browser.cache_ttl", "TORVALDS_WEB_BROWSER_CACHE_TTL",
            300, KIND_INTEGER,
            "How long a page that was read is served from memory instead of "
            "being fetched again, in seconds."),
    Setting("web_browser.cache_entries", "TORVALDS_WEB_BROWSER_CACHE_ENTRIES",
            16, KIND_INTEGER,
            "How many pages one session keeps in memory."),
    Setting("web_browser.follow_same_origin", "TORVALDS_WEB_BROWSER_FOLLOW_SAME_ORIGIN",
            True, KIND_BOOLEAN,
            "When true, a numbered link that leaves the host of the open "
            "page must be opened by its URL instead of followed by its "
            "number.  This is a deliberate pause and not a security "
            "boundary: a model that has the URL can always open it.  The "
            "controls are the egress policy and the page budget."),
    Setting("web_browser.timeout", "TORVALDS_WEB_BROWSER_TIMEOUT",
            10, KIND_INTEGER,
            "The time one request may take, in seconds."),

    # -- the human in the loop -------------------------------------------
    Setting("hitl.enabled", "TORVALDS_HITL_ENABLED",
            True, KIND_BOOLEAN,
            "Ask the operator before a risky tool call."),
    Setting("hitl.method", "TORVALDS_HITL_METHOD",
            "console", KIND_STRING,
            "How the question is asked: 'console' or 'whiptail'."),
    Setting("hitl.timeout", "TORVALDS_HITL_TIMEOUT",
            -1, KIND_INTEGER,
            "How long to wait for an answer, in seconds. -1 waits forever."),
    Setting("hitl.default_answer", "TORVALDS_HITL_DEFAULT_ANSWER",
            "", KIND_STRING,
            "The answer used when nobody replies in time."),
    Setting("hitl.runtime_toggle", "TORVALDS_HITL_RUNTIME_TOGGLE",
            True, KIND_BOOLEAN,
            "Allow the runtime toggle commands of the HITL."),

    # -- the statistics --------------------------------------------------
    Setting("stats.enabled", "TORVALDS_STATS_ENABLED",
            True, KIND_BOOLEAN,
            "Show the statistics of every request."),
    Setting("stats.format", "TORVALDS_STATS_FORMAT",
            "compact", KIND_STRING,
            "How the statistics are rendered: compact, detailed or json."),
    Setting("stats.verbose", "TORVALDS_STATS_VERBOSE",
            False, KIND_BOOLEAN,
            "Show the detailed statistics."),
    Setting("stats.persist", "TORVALDS_STATS_PERSIST",
            True, KIND_BOOLEAN,
            "Keep the statistics between the runs."),
    Setting("stats.max_history", "TORVALDS_STATS_MAX_HISTORY",
            500, KIND_INTEGER,
            "How many requests the statistics keep."),

    # -- the logging -----------------------------------------------------
    Setting("logging.level", None,
            "INFO", KIND_STRING,
            "The logging level: DEBUG, INFO, WARNING, ERROR or CRITICAL.",
            choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")),
    Setting("logging.file", "TORVALDS_LOG_FILE",
            None, KIND_STRING,
            "The log file. A bare name goes into the log directory.",
            example="agent.log"),
    Setting("logging.dir", "TORVALDS_LOG_DIR",
            "~/.torvalds/logs", KIND_STRING,
            "The directory that holds the log, the pointer and the rotations."),
    Setting("logging.max_size", "TORVALDS_LOG_MAX_SIZE",
            "10MB", KIND_RAW,
            "The size at which the log is rotated: B, KB, MB or GB."),
    Setting("logging.max_files", "TORVALDS_LOG_MAX_FILES",
            5, KIND_RAW,
            "How many rotated generations are kept."),
    Setting("logging.symlink", "TORVALDS_LOG_SYMLINK",
            None, KIND_STRING,
            "A second name for the pointer to the file with the highest "
            "number. The log file path is the pointer as well.",
            example="agent-current.log"),
    Setting("logging.timestamp", "TORVALDS_LOG_TIMESTAMP",
            "local", KIND_STRING,
            "How the date and the time are written in the log: local, utc, "
            "epoch or none.",
            choices=("local", "utc", "epoch", "none")),
    Setting("logging.context_size", "TORVALDS_LOG_CONTEXT_SIZE",
            True, KIND_BOOLEAN,
            "Log the size of the prompt with every request to the model."),
    # The level of the third-party libraries -- the parser of the
    # markdown, the HTTP client under the model server.  Their trace is
    # not the history of the agent, so it is lowered; the user can
    # raise it when a third-party library is the thing being debugged.
    # The level is never more verbose than the level of the agent.
    Setting("logging.third_party_level", "TORVALDS_LOG_THIRD_PARTY_LEVEL",
            "WARNING", KIND_STRING,
            "The level of the third-party libraries: markdown_it, httpx and "
            "httpcore. Their trace is not the history of the agent.",
            choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")),

    # -- the monitoring of the processes ---------------------------------
    #
    # The cadence the tree of the agent is read with.  The value is in
    # **milliseconds**: the file speaks in the unit the operator counts
    # in, and the agent converts it into the seconds its own clock
    # wants.  A cadence that is too short to be worth the cost is
    # refused by the TUI -- with a warning, and the default stands.
    Setting("processes_monitoring.pull_interval_ms",
            "TORVALDS_PROCESSES_MONITORING_PULL_INTERVAL",
            1000, KIND_INTEGER,
            "How often the tree of the agent is read, in milliseconds."),

    # -- the hot-keys of the TUI -----------------------------------------
    #
    # The chords the TUI is driven with.  They live in the file the
    # operator already has, and the operator may replace any of them:
    # a value replaces the default of its action and frees the key the
    # action had, and an empty value unbinds the action.
    #
    # A chord that cannot be read, a chord the operating system takes
    # and a chord that two actions ask for are refused by the TUI --
    # with a warning, and the default stands.  The validation belongs
    # to the hot-keys of the TUI, which own the list of the keys the
    # operating system takes.
    #
    # The settings have no environment variable: the file is the place
    # for them, and a variable would be a second place to look.
    Setting("hotkeys.toggle_telemetry", None,
            "Ctrl+T", KIND_STRING,
            "Show or hide the *Agent Telemetry & State* pane."),
    Setting("hotkeys.toggle_progress", None,
            "Ctrl+P", KIND_STRING,
            "Show or hide the *Workflow & Tool Progress* pane."),
    Setting("hotkeys.toggle_process", None,
            "Ctrl+R", KIND_STRING,
            "Show or hide the *Processes Monitoring* pane."),
    Setting("hotkeys.artifact_save", None,
            "Ctrl+A", KIND_STRING,
            "Save the answer of the last run as an artifact."),
    Setting("hotkeys.focus_next", None,
            "Tab", KIND_STRING,
            "Give the focus to the next pane."),
    Setting("hotkeys.focus_previous", None,
            "Shift+Tab", KIND_STRING,
            "Give the focus to the previous pane."),
    Setting("hotkeys.focus_input", None,
            "Esc", KIND_STRING,
            "Give the focus back to the command bar."),
    Setting("hotkeys.scroll_up", None,
            "Up", KIND_STRING,
            "Scroll the focused pane by one line."),
    Setting("hotkeys.scroll_down", None,
            "Down", KIND_STRING,
            "Scroll the focused pane by one line."),
    Setting("hotkeys.scroll_page_up", None,
            "PgUp", KIND_STRING,
            "Scroll the focused pane by one page."),
    Setting("hotkeys.scroll_page_down", None,
            "PgDn", KIND_STRING,
            "Scroll the focused pane by one page."),
    Setting("hotkeys.scroll_home", None,
            "Home", KIND_STRING,
            "Go to the top of the focused pane."),
    Setting("hotkeys.scroll_end", None,
            "End", KIND_STRING,
            "Go to the bottom of the focused pane."),
)


def _toml_string(value: Any) -> str:
    """A TOML basic string, with the characters that would end it escaped.

    A value that comes from the operator — a path with a backslash in
    it, a name with a quote in it — has to survive the trip into the
    file.  Without the escaping, ``C:\\Users\\<user>`` would be
    read back as ``C:Users<user>``.
    """
    text = str(value)
    escaped: list[str] = []
    for character in text:
        if character == "\\":
            escaped.append("\\\\")
        elif character == '"':
            escaped.append('\\"')
        elif character == "\n":
            escaped.append("\\n")
        elif character == "\t":
            escaped.append("\\t")
        elif ord(character) < 0x20 or ord(character) == 0x7F:
            escaped.append(f"\\u{ord(character):04X}")
        else:
            escaped.append(character)
    return '"' + "".join(escaped) + '"'


def _render_toml(value: Any, kind: str) -> str:
    """Render a value the way it would be written in the file.

    An integer is a number and a boolean is ``true`` — the template must
    not teach the operator to quote them, because a quoted number is a
    string, and a string where a number belongs is a typo waiting to
    happen.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if kind == KIND_INTEGER and isinstance(value, int):
        return str(value)
    if value is None:
        return '""'
    return _toml_string(value)


#: The line that sets an option: ``model = "x"``.
_ACTIVE_OPTION = re.compile(
    r"^(?P<indent>\s*)(?P<option>[A-Za-z0-9_-]+)(?P<space>\s*)=(?P<value>.*)$"
)

#: The commented line that shows an option: ``# model = "x"``.
_COMMENTED_OPTION = re.compile(
    r"^(?P<indent>\s*)#\s*(?P<option>[A-Za-z0-9_-]+)(?P<space>\s*)=(?P<value>.*)$"
)


#: The values that count as "yes".
TRUE_VALUES = ("true", "1", "yes", "on")
#: The values that count as "no".
FALSE_VALUES = ("false", "0", "no", "off")


@dataclass(frozen=True)
class Effective:
    """One setting, with the value that won and where it came from."""

    key: str
    value: Any
    source: str
    description: str = ""


class _Unset:
    """The marker of "the caller did not pass a default"."""

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<unset>"


UNSET = _Unset()


# ---------------------------------------------------------------------------
# The configuration
# ---------------------------------------------------------------------------

class Config:
    """The configuration of the agent, and the source of every value.

    The file is read **once**, when the object is created.  A file that
    is absent is not an error — that is the normal state of a fresh
    installation.  A file that cannot be read is a **warning**: the
    agent boots with the defaults, and the operator is told why.
    """

    def __init__(
        self,
        path: Optional[Path | str] = None,
        environ: Optional[Mapping[str, str]] = None,
        settings: Iterable[Setting] = SETTINGS,
    ) -> None:
        self.environ = os.environ if environ is None else environ
        self.path = (
            Path(path).expanduser()
            if path is not None
            else default_config_path(self.environ)
        )
        self.settings: dict[str, Setting] = {s.key: s for s in settings}

        #: The problems found in the file.  They are reported, never fatal.
        self.problems: list[str] = []

        #: The file that was **created** by :meth:`ensure_default`, when
        #: it was.  ``None`` when nothing was created.
        self.created: Optional[Path] = None

        #: The problems that were already reported.  A problem is reported
        #: **once**: the file is validated when it is read, and again
        #: when a setting is resolved, and the operator must not see the
        #: same line twice.
        self._reported: set[str] = set()

        #: The source of every value that was resolved.
        self._sources: dict[str, str] = {}

        self._data: dict[str, Any] = {}
        self.present = False
        self._load()

    # -- the file ---------------------------------------------------------

    def _load(self) -> None:
        """Read the file, if there is one."""
        if not self.path.is_file():
            return

        self.present = True
        try:
            with self.path.open("rb") as handle:
                self._data = tomllib.load(handle)
        except OSError as exc:
            self.problems.append(
                f"the config file {self.path} could not be read ({exc}) — "
                f"the defaults are used"
            )
            self._data = {}
            return
        except tomllib.TOMLDecodeError as exc:
            self.problems.append(
                f"the config file {self.path} is not valid TOML ({exc}) — "
                f"the defaults are used"
            )
            self._data = {}
            return

        self._check_keys()
        self._check_values()

    def _check_values(self) -> None:
        """Validate every setting the file carries.

        The file is checked **as a whole**, when it is read, and not only
        when a setting happens to be resolved: the operator must see
        every problem of the file at once, and not only the ones of the
        settings the agent happened to ask for.
        """
        for key, setting in self.settings.items():
            raw, present = self._file_value(key)
            if present:
                self._coerce(setting, raw)

    def _check_keys(self) -> None:
        """Report the keys the agent does not know.

        A typo in the file is invisible otherwise: the agent would simply
        ignore the setting and the operator would wonder why nothing
        changed.
        """
        known_sections = {s.section for s in self.settings.values()}
        for section, table in self._data.items():
            if not isinstance(table, dict):
                self._problem(
                    f"the section [{section}] of {self.path} is not a table"
                )
                continue
            if section not in known_sections:
                self._problem(
                    f"the section [{section}] of {self.path} is not known to "
                    f"the agent — it is ignored"
                )
                continue
            known_options = {
                s.option for s in self.settings.values() if s.section == section
            }
            for option in table:
                if option not in known_options:
                    self._problem(
                        f"the setting [{section}] {option} of {self.path} is "
                        f"not known to the agent — it is ignored"
                    )

    def _problem(self, message: str) -> None:
        """Report a problem — once."""
        if message in self._reported:
            return
        self._reported.add(message)
        self.problems.append(message)

    # -- the values -------------------------------------------------------

    def _file_value(self, key: str) -> tuple[Any, bool]:
        """The value the file carries for a setting, and whether it has one."""
        setting = self.settings.get(key)
        if setting is None:
            return None, False
        table = self._data.get(setting.section)
        if not isinstance(table, dict):
            return None, False
        if setting.option not in table:
            return None, False
        return table[setting.option], True

    def _coerce(self, setting: Setting, raw: Any) -> tuple[Any, bool]:
        """Coerce a value to the kind of the setting.

        Returns the value and whether it could be coerced.  A value that
        cannot be coerced is a **problem**, and the setting falls back to
        its default — the agent must not die because a file has a typo.
        """
        if setting.kind == KIND_RAW:
            return raw, True

        if setting.kind == KIND_INTEGER:
            if isinstance(raw, bool):
                self._problem(
                    f"the setting {setting.key} must be a number, not a "
                    f"boolean"
                )
                return None, False
            try:
                return int(raw), True
            except (TypeError, ValueError):
                self._problem(
                    f"the setting {setting.key} must be a number, not {raw!r}"
                )
                return None, False

        if setting.kind == KIND_BOOLEAN:
            if isinstance(raw, bool):
                return raw, True
            text = str(raw).strip().lower()
            if text in TRUE_VALUES:
                return True, True
            if text in FALSE_VALUES:
                return False, True
            self._problem(
                f"the setting {setting.key} must be true or false, not {raw!r}"
            )
            return None, False

        # A string.
        if isinstance(raw, (dict, list)):
            self._problem(
                f"the setting {setting.key} must be a single value, not "
                f"{raw!r}"
            )
            return None, False
        value = str(raw)

        if setting.choices:
            for choice in setting.choices:
                if choice.lower() == value.strip().lower():
                    return choice, True
            self._problem(
                f"the setting {setting.key} must be one of "
                f"{', '.join(setting.choices)} — not {raw!r}"
            )
            return None, False

        return value, True

    def get(self, key: str, default: Any = UNSET) -> Any:
        """The value of a setting, and where it came from.

        The chain is **environment variable, then config file, then the
        default**.  The flag is not part of it — the flag is applied by
        the orchestrator, and it is recorded with :meth:`flag`.

        Args:
            key: The dotted name of the setting, e.g. ``llm.model``.
            default: Overrides the default of the setting.  ``None``
                     therefore means "no default at all", which is how
                     the caller asks whether the file carries a value.

        Returns:
            The value that won.
        """
        setting = self.settings.get(key)
        if setting is None:
            raise KeyError(f"unknown setting: {key}")

        fallback = setting.default if default is UNSET else default

        # 1. The environment variable.
        if setting.env_var:
            raw = self.environ.get(setting.env_var)
            if raw is not None and str(raw).strip():
                value, ok = self._coerce(setting, raw)
                if ok:
                    self._sources[key] = Source.environment(setting.env_var)
                    return value

        # 2. The config file.
        raw, present = self._file_value(key)
        if present:
            value, ok = self._coerce(setting, raw)
            if ok:
                self._sources[key] = Source.file(self.path)
                return value

        # 3. The default.
        self._sources[key] = Source.DEFAULT
        return fallback

    def flag(self, key: str, value: Any) -> Any:
        """Record that the **flag** won for a setting, and return the value.

        The orchestrators apply the flags themselves — they already did,
        long before this file existed.  This only records where the value
        came from, so that ``\\config`` can tell the operator that their
        flag beat their file.
        """
        self._sources[key] = Source.FLAG
        return value

    def source(self, key: str) -> str:
        """Where the value of a setting came from."""
        return self._sources.get(key, Source.DEFAULT)

    def effective(self) -> list[Effective]:
        """Every setting, with the value that won and where it came from.

        The settings that were never resolved are skipped — the caller
        decides which ones the agent actually uses.
        """
        rows: list[Effective] = []
        # The order of the registry, not the order of the resolution: the
        # table the operator reads must not depend on which setting
        # happened to be asked for first.
        for key, setting in self.settings.items():
            if key not in self._sources:
                continue
            rows.append(
                Effective(
                    key=key,
                    value=self.get(key),
                    source=self.source(key),
                    description=setting.description,
                )
            )
        return rows

    # -- the template -----------------------------------------------------

    def default_template(self) -> str:
        """A commented configuration file with every setting and its default.

        It is what ``--write-default-config`` writes, and it is the
        answer to "what can I put in there?".
        """
        lines = [
            "# The configuration of the Torvalds agent.",
            "#",
            "# Every setting below is shown with its default.  Uncomment a",
            "# line and change the value to make it yours.",
            "#",
            "# The environment variable of a setting overrides this file, and",
            "# the command line flag overrides both.  The order is:",
            "#",
            "#     flag  >  environment variable  >  this file  >  default",
            "#",
            "# A broken file is a warning, not a failed boot: the agent",
            "# starts with the defaults and tells you what it could not read.",
            "",
        ]
        section = None
        for setting in self.settings.values():
            if setting.section != section:
                section = setting.section
                lines.append("")
                lines.append(f"[{section}]")
            if setting.description:
                lines.append(f"# {setting.description}")
            if setting.env_var:
                lines.append(f"# Overrides: {setting.env_var}")
            value = setting.default
            if value is None:
                value = setting.example
            lines.append(
                f"# {setting.option} = {_render_toml(value, setting.kind)}"
            )
        lines.append("")
        return "\n".join(lines)

    def ensure_default(self) -> Optional[Path]:
        """Create the configuration file, if it is not there yet.

        The agent writes the **template** into the default location when
        it starts and the file is not there.  The template carries **no
        settings** — every one of its lines is a comment — so the file
        changes nothing about the way the agent runs.  It is a starting
        point for the operator, not a change of behaviour.

        Only the **default** location is written to.  A file the operator
        named with ``TORVALDS_CONFIG`` is theirs: they pointed at it on
        purpose, and a file that is not there is not an invitation to
        create one.

        Nothing here is fatal.  A home directory that cannot be written
        to is a **problem**, and the agent boots.

        Returns:
            The path that was created, or ``None`` when nothing was
            written.
        """
        env = self.environ
        if (env.get(CONFIG_PATH_ENV) or "").strip():
            # The operator named the file with the environment variable.
            # They pointed at it on purpose, and a file that is not there
            # is not an invitation to create one.
            return None
        if self.path != default_config_dir(env) / CONFIG_FILENAME:
            # It is not the default location either — it was named in the
            # code, or by the caller.  It is not ours to create.
            return None

        if self.path.is_symlink():
            self.problems.append(
                f"the configuration file {self.path} is a symbolic link — "
                f"the defaults are used"
            )
            return None

        if self.path.exists():
            # It is there, and it is never overwritten.
            self.present = self.path.is_file()
            return None

        try:
            written = self.write_default()
        except OSError as exc:
            if isinstance(exc, FileExistsError) and self.path.exists():
                # Another agent created it between the check and the
                # write.  The file is there, and it is not ours.
                self.present = True
                return None
            self.problems.append(
                f"the configuration file {self.path} could not be created "
                f"({exc}) — the defaults are used"
            )
            return None

        self.present = True
        self.created = written
        return written

    def set_value(self, key: str, raw: Any) -> tuple[Any, Optional[str]]:
        """Write a setting into the configuration file.

        The file is **edited**, not rewritten: the comments of the
        operator, the order of the settings, and everything that is not
        this setting are left exactly as they were.  A setting that is
        not in the file yet is added to its section — and a setting that
        is in the file **commented out** is uncommented, because that is
        where the template leaves it.

        The value is coerced exactly as a value that was **read** is
        coerced, so the file can never carry a value the agent would
        refuse.

        The file is read **once**, when the agent starts.  A setting
        that the agent resolved at the start of the session applies on
        the next start; the ones that are resolved while it runs apply
        at once.

        Args:
            key: The dotted name of the setting — ``llm.model``.
            raw: The value, as the operator typed it.

        Returns:
            The value that was written, and the problem when there was
            one.  A problem is never fatal.
        """
        setting = self.settings.get(key)
        if setting is None:
            problem = f"there is no setting called {key}"
            self.problems.append(problem)
            return None, problem

        value, ok = self._coerce(setting, raw)
        if not ok:
            # The coercion has said what is wrong with the value.
            problem = (
                self.problems[-1]
                if self.problems
                else f"the value of {key} is not usable"
            )
            return None, problem

        try:
            if self.path.is_file():
                current = self.path.read_text(encoding="utf-8")
            else:
                current = self.default_template()
            edited = _edit_setting(current, setting, value)
            self._write_text(edited)
        except OSError as exc:
            problem = (
                f"the configuration file {self.path} could not be written "
                f"({exc})"
            )
            self.problems.append(problem)
            return None, problem

        # The file changed: the values it carries are the ones now.
        self._load()
        return value, None

    def _write_text(self, text: str) -> None:
        """Write the file, atomically, and keep it private.

        The file is written **beside** the old one and moved over it,
        so a crash in the middle cannot leave a half-written file where
        the configuration was.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(self.path.parent),
            prefix=self.path.name + ".",
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle:
                handle.write(text)
            os.chmod(handle.name, 0o600)
            os.replace(handle.name, self.path)
        except BaseException:
            # A half-written file is worse than no file.
            try:
                os.unlink(handle.name)
            except OSError:
                pass
            raise

    def write_default(
        self,
        path: Optional[Path | str] = None,
        overwrite: bool = False,
    ) -> Path:
        """Write the commented template, and return the path it was written to.

        The file is created with the mode ``0600`` **at creation**: it may
        hold a host, a model and a path, and it belongs to the operator
        alone — a file that is briefly readable by every account on the
        box is a file that was exposed.  Creating it with the mode is
        the only way to be sure there is no such moment.

        On **Windows** the mode is not a mode: there are no POSIX
        permissions there, and the access is decided by the ACL of the
        directory.  The mode is still asked for — it costs nothing, and
        it keeps the file writable, which is what the agent needs.

        An existing file is **not** overwritten.  The template is a
        starting point, and the settings the operator wrote into it are
        worth more than a fresh copy of the defaults: running
        ``--write-default-config`` twice must not throw away what was
        written in between.

        A symbolic link is **never** written through.  The link and the
        file it points at are two different things, and only the operator
        knows which one they meant.

        Args:
            path: Where to write.  The configured path when it is omitted.
            overwrite: Write over an existing file.  Off by default.

        Returns:
            The path that was written.

        Raises:
            FileExistsError: The file is there already, or the path is a
                symbolic link, and nothing was written.
        """
        target = Path(path).expanduser() if path is not None else self.path

        if target.is_symlink():
            raise FileExistsError(
                f"{target} is a symbolic link — the template was not written"
            )
        if target.exists() and not overwrite:
            raise FileExistsError(
                f"{target} already exists — the template was not written, "
                f"and the file was left as it is"
            )

        target.parent.mkdir(parents=True, exist_ok=True)

        # O_EXCL makes the creation atomic: the file is either created
        # here, or it was there already and nothing is written to it.
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        if not overwrite:
            flags |= os.O_EXCL
        handle = os.open(target, flags, 0o600)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(self.default_template())
        except BaseException:
            # A half-written template is worse than no template.
            try:
                os.unlink(target)
            except OSError:
                pass
            raise

        try:
            os.chmod(target, 0o600)
        except OSError:
            # A filesystem without the mode is not a reason to fail.
            pass
        return target


#: The configuration of the running agent.
#:
#: It is read once, when the module is imported, because the
#: orchestrators read their settings at import time — that is where the
#: environment variables were read before, and the file must not be read
#: later than the environment.
config = Config()
