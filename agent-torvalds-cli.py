"""
Torvalds AI Agent - Main Orchestrator

This is the actual agent that coordinates all toolkits. It provides a unified
interface to all capabilities with support for three startup modes:
  1. Default: on-demand tool retrieval (top-8 tools per query)
  2. Full: --full loads all tools upfront
  3. Select: --select lets the user interactively choose which tools to load

Features:
  - Real-time event streaming from workflow
  - Spinner pause/resume during interactive tools
  - Agent state tracking and management
  - Whiptail password dialog integration
  - Dynamic logging level control via --log-level CLI argument
  - Graceful signal handling (SIGINT/SIGTERM) for clean shutdown
  - Human-in-the-Loop (HITL) support with runtime toggle
  - Project Management: auto-scan, workspace config, project context injection
  - Interactive startup tool selection with --select
  - Runtime Prompt Injection: dynamic system prompt generation based on active project
  - Optional context guard: trims the prompt to the model's context window
    (--context-guard-on)

Usage:
    python agent-torvalds-cli.py              # Default mode (retriever-based, INFO logging)
    python agent-torvalds-cli.py --full       # Load all tools upfront
    python agent-torvalds-cli.py --select     # Interactively select tools before starting
    python agent-torvalds-cli.py --top-k 10   # Adjust retrieval count
    python agent-torvalds-cli.py --no-stats   # Disable request statistics
    python agent-torvalds-cli.py --log-level DEBUG  # Enable debug logging
    python agent-torvalds-cli.py --auto-scan  # Auto-scan and configure projects on startup
    python agent-torvalds-cli.py --project-type Python  # Override auto-detected project type
    python agent-torvalds-cli.py --project-path /path/to/project  # Load and work on a specific project
    python agent-torvalds-cli.py --no-prompt-injection  # Disable dynamic prompt injection
    python agent-torvalds-cli.py --context-guard-on    # Trim the prompt to the context window

Environment Variables:
    TORVALDS_HITL_ENABLED       Enable/disable HITL (default: true)
    TORVALDS_HITL_METHOD        Input method: 'console' or 'whiptail' (default: console)
    TORVALDS_HITL_TIMEOUT       Timeout in seconds for HITL prompts; -1 = wait
                                for the user forever, no timeout (default: -1)
    TORVALDS_HITL_DEFAULT_ANSWER Default answer on timeout (default: empty)
    TORVALDS_HITL_RUNTIME_TOGGLE  Enable/disable runtime toggle commands (default: true)
    TORVALDS_PROMPT_INJECTION   Enable/disable runtime prompt injection (default: true)
    TORVALDS_PROMPT_TEMPLATE    Path to custom prompt template file
    TORVALDS_INCLUDE_RECOMMENDATIONS  Include tool recommendations in prompt (default: true)
    TORVALDS_CONTEXT_GUARD   Enable/disable the context guard (default: false)
"""
import asyncio
import argparse
import json
import logging
import os
import signal
import sys
import uuid
import platform
from pathlib import Path
from typing import Optional, List

from llama_index.core.callbacks import CallbackManager
from llama_index.core.base.llms.types import ChatMessage
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.memory import ChatMemoryBuffer
from llama_index.core.tools import FunctionTool
from rich import status
from rich.console import Console
from rich.markdown import Markdown

# ---------------------------------------------------------------------------
# Import toolkits
# ---------------------------------------------------------------------------
# The database toolkit lives in ``toolkits/`` and is optional.  It can
# fail to import for two reasons: the database drivers are not installed
# (``ImportError``), and its configuration file -
# ``db_toolkit_config.yaml``, which it reads at import time - is missing
# or malformed (``FileNotFoundError`` / ``yaml.YAMLError``).  Neither may
# take the agent down, so the adapter is imported behind a guard.
try:
    from toolkits.db_toolkit.agent_db_toolkit import (
        get_all_tools as get_db_tools,
    )
except Exception:  # pragma: no cover - the toolkit is optional

    def get_db_tools() -> list:
        """The DB toolkit is unavailable - expose no tools."""
        return []


# The math, Git, GitHub, MikroTik, Shodan, OS, Linux, APT and Windows
# toolkits live in ``toolkits/`` and are optional.  A missing or broken
# toolkit has to degrade to "no tools", never to a failed boot, so the
# adapters are imported behind a guard.
try:
    from toolkits.os_toolkit.agent_os_toolkit import (
        get_all_tools as get_os_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_os_tools() -> list:
        """The OS toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.apt_toolkit.agent_apt_toolkit import (
        get_all_tools as get_apt_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_apt_tools() -> list:
        """The APT toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.windows_toolkit.agent_windows_toolkit import (
        get_all_tools as get_windows_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_windows_tools() -> list:
        """The Windows toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.linux_toolkit.agent_linux_toolkit import (
        get_all_tools as get_linux_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_linux_tools() -> list:
        """The Linux toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.git_toolkit.agent_git_toolkit import (
        get_all_tools as get_git_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_git_tools() -> list:
        """The Git toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.github_toolkit.agent_github_toolkit import (
        get_all_tools as get_github_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_github_tools() -> list:
        """The GitHub toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.math_toolkit.agent_math_toolkit import (
        get_all_tools as get_math_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_math_tools() -> list:
        """The math toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.mikrotik_routeros.agent_mikrotik_toolkit import (
        get_all_tools as get_mikrotik_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_mikrotik_tools() -> list:
        """The MikroTik toolkit is unavailable - expose no tools."""
        return []


try:
    from toolkits.shodan_toolkit.agent_shodan_toolkit import (
        get_all_tools as get_shodan_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_shodan_tools() -> list:
        """The Shodan toolkit is unavailable - expose no tools."""
        return []


# The web toolkit hands the agent the search of the web and the reader of a
# page - the two core modules that were written, tested and imported by
# nothing.  It is optional, and it answers an empty list of its own when both
# of its switches are off, so an operator who set them sees the agent it was
# before this toolkit existed.
try:
    from toolkits.web_toolkit.agent_web_toolkit import (
        get_all_tools as get_web_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_web_tools() -> list:
        """The web toolkit is unavailable - expose no tools."""
        return []


# The MCP toolkit talks to the Model Context Protocol servers of the
# operator.  It is optional, and a server that is not running is a
# warning and not a failed boot - the adapter handles that itself.
try:
    from toolkits.mcp_toolkit.agent_mcp_toolkit import (
        get_all_tools as get_mcp_tools,
        get_always_on_tools as get_mcp_always_on_tools,
    )
except ImportError:  # pragma: no cover - the toolkit is optional

    def get_mcp_tools() -> list:
        """The MCP toolkit is unavailable - expose no tools."""
        return []

    def get_mcp_always_on_tools() -> list:
        """The MCP toolkit is unavailable - expose no tools."""
        return []


from agent_cache_system import (
    get_all_tools as get_cache_tools,
    start_session,
    increment_session_commands,
    save_request_stats,
    get_stats_summary,
)

# ---------------------------------------------------------------------------
# Chat History Manager (multi-user, multi-session chat history)
# ---------------------------------------------------------------------------
from chat_manager.startup import (
    initialize_chat_manager,
    get_chat_manager,
    get_memory_buffer,
    shutdown_chat_manager,
    select_startup_session,
)
from chat_manager.commands.handler import is_chat_command, handle_chat_command

# ---------------------------------------------------------------------------
# Interactive command registry (powers the \help command)
# ---------------------------------------------------------------------------
from components.command_registry import (
    HelpOptions,
    build_help_text,
    is_help_command,
)
from components.tui.project_manager_view import (
    handle_project_command_markdown,
    is_project_command,
)
from components.mikrotik_commands import (
    handle_mikrotik_command,
    is_mikrotik_command,
)
from components.web_commands import (
    handle_web_command,
    is_web_command,
)
from components.hitl_question_command import (
    is_question_command,
    run_question_command,
)

# ---------------------------------------------------------------------------
# Stats handler
# ---------------------------------------------------------------------------
from components.stats_handler import (
    RequestStatsHandler,
    StatsRenderer,
    bind_callback_manager,
    STATS_ENABLED,
    STATS_PERSIST,
    STATS_VERBOSE,
    STATS_FORMAT,
)

# ---------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------
from components.chat_message import NO_ANSWER, to_answer_string
from components.ollama_config import apply_context_window, get_ollama_base_url
from components.system_prompt import SYSTEM_PROMPT_TEMPLATE
from components.config import config
from components.config_view import handle_config
from components.console_output import print_verbatim
from components.cli_shell_mode import CliShellMode
from components.skills_tools import build_skills
from components.file_logging import (
    DEFAULT_TIMESTAMP,
    LogFileConfig,
    add_logging_arguments,
    build_file_handler,
    build_formatter,
    resolve_config,
)
from components.third_party_logging import quiet_third_party_loggers
from components.spinner_controller import SpinnerController
from components.state_handler import StateHandler
from components.event_consumer import EventConsumer
from components.llm_retry import RetryingOllama

# ---------------------------------------------------------------------------
# HITL Components (Step 8: Agent Integration)
# ---------------------------------------------------------------------------
from components.human_loop_handler import HumanLoopHandler
from components.hitl_agent import HITLFunctionAgent
from components.timeout_manager import TimeoutManager
from components.hitl_timeout import describe_timeout
from components.hitl_runtime_toggle import HITLRuntimeToggle
from components.console_input_module import ConsoleInputModule
from components.whiptail_input_module import WhiptailInputModule

# ---------------------------------------------------------------------------
# Project Management (Step 05) - imported from agent_project_manager
# ---------------------------------------------------------------------------
from project_manager.agent_project_manager_toolkit import (
    get_all_tools as get_project_manager_tools,
    load_project,
    build_project_context,
    initialize_project_management,
    ensure_project_skills_folder,
)

# ---------------------------------------------------------------------------
# Runtime Prompt Injection (Step 06)
# ---------------------------------------------------------------------------
from project_manager.prompt_engine import PromptTemplateEngine

# ---------------------------------------------------------------------------
# Configuration
#
# Every value is resolved through components/config.py, which reads the
# configuration file (``~/.config/torvalds/config.toml``) and the
# environment variable of the setting.  The variable wins, the file is
# the layer underneath it, and the built-in default is the last resort.
# The command line flag overrides all of them, in main().
# ---------------------------------------------------------------------------
REQUEST_TIMEOUT = config.get("llm.request_timeout")
# How many times a failed model request is sent again, and how long the
# agent waits before it sends it again.
MAX_RETRIES = config.get("llm.max_retries")
RETRY_DELAY = config.get("llm.retry_delay")
MAX_ITERATIONS = config.get("llm.max_iterations", default=50)
MODEL = config.get("llm.model")
# Endpoint of the Ollama server that hosts the chat model.
OLLAMA_BASE_URL = get_ollama_base_url()
SIMILARITY_TOP_K = config.get("agent.top_k")

# Feature flags for event streaming
ENABLE_EVENT_STREAMING = config.get("agent.event_streaming")
ENABLE_VERBOSE_EVENTS = config.get("agent.verbose_events", default=False)

# ---------------------------------------------------------------------------
# HITL Configuration via Environment Variables and the Configuration File
# ---------------------------------------------------------------------------
HITL_ENABLED = config.get("hitl.enabled")
HITL_METHOD = config.get("hitl.method")  # "console" or "whiptail"
# ``-1`` means *no timeout*: the agent waits for the user's answer
# constantly, for as long as it takes.  See components/hitl_timeout.py.
HITL_TIMEOUT = config.get("hitl.timeout")
HITL_DEFAULT_ANSWER = config.get("hitl.default_answer")
HITL_RUNTIME_TOGGLE = config.get("hitl.runtime_toggle")

# ---------------------------------------------------------------------------
# Context Guard Configuration
# ---------------------------------------------------------------------------
# The context guard trims the prompt to the model's context window, so that
# a long tool-using run does not overflow it (the server truncates the
# prompt from the front and drops the user request, which makes the model
# template fail with "No user query found in messages.").  It is **off by
# default**: the guard changes what the model is shown, and the operator
# asks for it explicitly with --context-guard-on.
CONTEXT_GUARD_ENABLED = config.get("agent.context_guard")

# The size of the prompt is logged with every request to the model, so the
# operator sees the context grow before it overflows.  The flag
# (--no-context-log) turns it off; the environment variable and the
# configuration file turn it off as well.
CONTEXT_SIZE_LOGGING_ENABLED = config.get("logging.context_size")

# The skills are the procedures the agent loads on demand.  The catalog is
# **not** put in the prompt: it is fetched with a tool call, so the prompt
# does not grow with the number of skills.  See components/skills.py and
# investigate/agent-skills/.
SKILLS_ENABLED = config.get("skills.enabled")
SKILLS_DIRS = config.get("skills.dirs") or ""
SKILLS_CATALOG_IN_PROMPT = config.get("skills.catalog_in_prompt")
SKILLS_BODY_TOKEN_LIMIT = config.get("skills.body_token_limit")


# ---------------------------------------------------------------------------
# Active HITL configuration (mutated by the CLI flags in main())
# ---------------------------------------------------------------------------
# These are module-level so both the agent factory and the runtime loop see
# the effective configuration.  The CLI flags override the environment
# variables in main().
hitl_enabled: bool = HITL_ENABLED
hitl_method: str = HITL_METHOD
hitl_timeout: int = HITL_TIMEOUT
hitl_default_answer: str = HITL_DEFAULT_ANSWER

# ---------------------------------------------------------------------------
# Active context guard configuration (mutated by the CLI flag in main())
# ---------------------------------------------------------------------------
# Module-level so the agent factory and the runtime loop see the effective
# configuration.  The CLI flag overrides the environment variable in main().
context_guard_enabled: bool = CONTEXT_GUARD_ENABLED

# ---------------------------------------------------------------------------
# Active context size logging (mutated by the CLI flag in main())
# ---------------------------------------------------------------------------
# Module-level so the agent factory sees the effective configuration.
context_logging_enabled: bool = CONTEXT_SIZE_LOGGING_ENABLED

# ---------------------------------------------------------------------------
# Runtime Prompt Injection Configuration
# ---------------------------------------------------------------------------
PROMPT_INJECTION_ENABLED = config.get("agent.prompt_injection")
PROMPT_TEMPLATE_PATH = config.get("agent.prompt_template")
INCLUDE_TOOL_RECOMMENDATIONS = config.get("agent.tool_recommendations")

# ---------------------------------------------------------------------------
# System Prompt Configuration
# ---------------------------------------------------------------------------

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Global Prompt Template Engine instance
# ---------------------------------------------------------------------------
prompt_engine: Optional[PromptTemplateEngine] = None


def _load_custom_template(template_path: str) -> Optional[str]:
    """
    Load a custom prompt template from file.

    Args:
        template_path: Path to the template file.

    Returns:
        Template string if file exists and is readable, None otherwise.
    """
    if not template_path:
        return None

    path = Path(template_path)
    if not path.exists():
        logger.warning(f"Prompt template file not found: {template_path}")
        return None

    try:
        content = path.read_text(encoding="utf-8")
        logger.info(f"Loaded custom prompt template from {template_path}")
        return content
    except Exception as e:
        logger.error(f"Failed to load prompt template: {e}")
        return None


def _initialize_prompt_engine() -> None:
    """Initialize the global prompt template engine."""
    global prompt_engine

    custom_template = _load_custom_template(PROMPT_TEMPLATE_PATH)

    prompt_engine = PromptTemplateEngine(
        workspace_path=".",
        system_prompt_template=custom_template,
        include_tool_recommendations=INCLUDE_TOOL_RECOMMENDATIONS,
        include_custom_instructions=True,
    )

    logger.info(
        f"Prompt injection: {'enabled' if PROMPT_INJECTION_ENABLED else 'disabled'}, "
        f"template: {'custom' if custom_template else 'default'}, "
        f"recommendations: {'enabled' if INCLUDE_TOOL_RECOMMENDATIONS else 'disabled'}"
    )


# Initialize prompt engine at module level
_initialize_prompt_engine()


def build_system_prompt(
    user_input: str = "",
    force_project: Optional[str] = None,
    custom_instructions: Optional[str] = None,
) -> str:
    """
    Build the full system prompt with dynamic project context injection.

    Uses the PromptTemplateEngine for runtime prompt injection when enabled,
    otherwise falls back to the legacy static prompt with project context.

    Args:
        user_input: User input string (used for project detection).
        force_project: Force a specific project name (overrides detection).
        custom_instructions: Additional custom instructions to include.

    Returns:
        str: Complete system prompt string.
    """
    if PROMPT_INJECTION_ENABLED and prompt_engine is not None:
        return prompt_engine.generate_prompt(
            user_input=user_input,
            force_project=force_project,
            custom_instructions=custom_instructions,
        )

    # Legacy fallback: static prompt with project context
    project_context = build_project_context()
    return SYSTEM_PROMPT_TEMPLATE.format(project_context=project_context)


# Default system prompt (without project context — populated at runtime)
SYSTEM_PROMPT = build_system_prompt()

# ---------------------------------------------------------------------------
# Logging Configuration
# ---------------------------------------------------------------------------

VALID_LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
DEFAULT_LOG_LEVEL = "INFO"


def configure_logging(
    level_name: str = DEFAULT_LOG_LEVEL,
    file_config: Optional[LogFileConfig] = None,
    timestamp: str = DEFAULT_TIMESTAMP,
) -> None:
    """
    Centralized logging configuration.

    Sets up the root logger with the specified level, a consistent format
    including timestamps and module names, and outputs to stderr (best
    practice — keeps logs separate from stdout).

    The file logging is a **tee**: when ``file_config`` is given, the
    records go to the rotating log file *as well as* to stderr, and the
    operator still sees them in the terminal.

    The function is called **twice**: once at module level, and once
    after the command line is parsed.  The second call uses
    ``force=True``, which removes and closes the handlers of the first —
    so the file handler is added by the second call, the one that knows
    the flags, and the module-level call stays stderr-only.

    Args:
        level_name: Logging level name (DEBUG, INFO, WARNING, ERROR, CRITICAL).
                    Defaults to INFO.
        file_config: The resolved file-logging configuration, or ``None``
                     for stderr only (the default).
        timestamp: How the date and the time are written in the log:
                   ``local``, ``utc``, ``epoch`` or ``none``.
    """
    level = getattr(logging, level_name.upper(), logging.INFO)

    # The formatter is built once, and every handler carries it — the
    # stderr and the file of the log write the same line.  The format
    # is not given to basicConfig(): it would only reach the handlers
    # that have no formatter of their own, and the file of the TUI is
    # built elsewhere.
    formatter = build_formatter(timestamp)
    handlers = [logging.StreamHandler(sys.stderr)]
    handlers[0].setFormatter(formatter)

    if file_config is not None:
        file_handler = build_file_handler(file_config, level, timestamp)
        if file_handler is not None:
            handlers.append(file_handler)

    logging.basicConfig(
        level=level,
        handlers=handlers,
        force=True,  # Reconfigure even if basicConfig was already called
    )

    # The third-party libraries write a line for every rule they try and
    # for every request they make, and the TUI renders the document pane
    # on every frame — so the log was almost nothing but those lines.
    # Their trace is not the history of the agent.  The level of the root
    # logger stays what the user asked for, and the level of the
    # libraries is lowered — never below the level of the agent.
    quiet_third_party_loggers()


# Apply default logging configuration at module level
configure_logging(DEFAULT_LOG_LEVEL)

console = Console()
stats_renderer = StatsRenderer(console)


# ---------------------------------------------------------------------------
# Global spinner controller instance (accessed by toolkit modules)
# ---------------------------------------------------------------------------
spinner_controller = SpinnerController(console)


# ---------------------------------------------------------------------------
# HITL Runtime Toggle (global instance)
# ---------------------------------------------------------------------------
hitl_toggle = HITLRuntimeToggle(
    initial_state=HITL_ENABLED,
    console=console,
)


# ---------------------------------------------------------------------------
# HITL Handler (global instance — wired into callback manager)
# ---------------------------------------------------------------------------
# Note: event_consumer is set later after it's created
human_loop_handler = HumanLoopHandler(
    input_method=HITL_METHOD,
    default_timeout=HITL_TIMEOUT,
    default_answer=HITL_DEFAULT_ANSWER,
    console=console,
    enable_hitl=HITL_ENABLED,
    runtime_toggle=hitl_toggle,
)


# ---------------------------------------------------------------------------
# Chat History Manager shutdown helper
# ---------------------------------------------------------------------------

def _shutdown_chat_manager() -> None:
    """
    Shut down the ChatHistoryManager singleton, if it is running.

    Safe to call multiple times and when the manager was never started.
    """
    try:
        from chat_manager.startup import shutdown_chat_manager as _shutdown

        _shutdown()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Signal handling for graceful shutdown
# ---------------------------------------------------------------------------

_shutdown_requested = False


def _signal_handler(signum, frame):
    """
    Handle SIGINT (Ctrl+C) and SIGTERM for graceful shutdown.

    Stops the spinner, ends the session, and exits cleanly.
    If called a second time, force-exits immediately.
    """
    global _shutdown_requested

    if _shutdown_requested:
        # Second signal — force exit without further cleanup
        console.print("\n[yellow]Force quitting...[/yellow]")
        spinner_controller.stop()
        try:
            from agent_cache_system import end_session
            end_session()
        except Exception:
            pass
        sys.exit(130 if signum == signal.SIGINT else 143)

    _shutdown_requested = True
    spinner_controller.stop()
    console.print("\n[yellow]Signal received, shutting down gracefully...[/yellow]")

    try:
        from agent_cache_system import end_session
        end_session()
    except Exception:
        pass

    _shutdown_chat_manager()

    console.print("[yellow]Goodbye![/yellow]")
    sys.exit(0 if signum == signal.SIGTERM else 0)


def _setup_signal_handlers():
    """Register signal handlers for graceful shutdown."""
    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)


# ---------------------------------------------------------------------------
# Helper: collect all tools from every toolkit
# ---------------------------------------------------------------------------

def _collect_all_tools() -> List[FunctionTool]:
    """
    Gather every available tool from all toolkit modules.

    This mirrors the tool collection logic used in both the retriever
    and full-loading modes, so the --select mode sees the same set
    of tools that would otherwise be available.

    Returns:
        List of all FunctionTool instances.
    """
    all_tools = (
        get_math_tools()
        + get_git_tools()
        + get_github_tools()
        + get_os_tools()
        + get_db_tools()
        + get_apt_tools()
        + get_cache_tools()
        + get_project_manager_tools()
        + get_mikrotik_tools()
        + get_shodan_tools()
        + get_web_tools()
        + get_mcp_tools()
    )

    os_name = platform.system()
    if os_name == "Windows":
        all_tools += get_windows_tools()
    elif os_name == "Linux":
        all_tools += get_linux_tools()

    return all_tools


# ---------------------------------------------------------------------------
# Agent factory
# ---------------------------------------------------------------------------

def create_agent(
    use_retriever: bool = True,
    top_k: int = SIMILARITY_TOP_K,
    tools: Optional[List[FunctionTool]] = None,
    system_prompt: Optional[str] = None,
    callback_manager: Optional[CallbackManager] = None,
    project_root: Optional[Path] = None,
):
    """
    Create and configure the Torvalds agent.

    Args:
        use_retriever: If True, use on-demand tool retrieval.
                       If False, load tools upfront.
        top_k: Number of tools to retrieve per query (only used with retriever mode).
        tools: Pre-selected list of tools (used when --select is active).
               If None and use_retriever is False, all tools are loaded.
        system_prompt: Optional custom system prompt (includes project context).
        callback_manager: Optional callback manager to install on the LLM
                         instance. This is the manager LlamaIndex actually uses
                         for LLM-level events (token streaming, LLM call
                         start/end). The manager passed to ``FunctionAgent`` is
                         silently dropped — FunctionAgent is a Pydantic model
                         with no ``callback_manager`` field — so it must be
                         bound to the LLM (see
                         ``components.stats_handler.bind_callback_manager``).
        project_root: The path of the project the agent works in.  Its
                      ``.torvalds/skills`` folder holds the local skills
                      of the project, and they win over the ones of the
                      operator.

    Returns:
        FunctionAgent instance
    """
    # The LLM asks again when the server fails for a reason that passes -
    # a model that died, a server that is busy, a connection that was cut.
    # The request is the same one: the tools that already ran are not run
    # again, and the conversation is not lost.
    llm = RetryingOllama(
        model=MODEL,
        base_url=OLLAMA_BASE_URL,
        request_timeout=REQUEST_TIMEOUT,
        temperature=0.0,
        callback_manager=callback_manager,
        max_retries=MAX_RETRIES,
        retry_delay=RETRY_DELAY,
    )

    # The model's advertised context length is its maximum, not what the
    # server actually uses.  A prompt that exceeds the real window is
    # truncated from the front by the server, which drops the user request
    # and makes the model template fail with "No user query found in
    # messages.".  Tell the LLM the truth so the context guard can size
    # the prompt correctly.
    apply_context_window(llm)

    chat_memory = get_memory_buffer()

    # Use provided system prompt or build one with project context
    prompt = system_prompt or build_system_prompt()

    # The skills are the procedures the agent loads on demand.  They cost
    # nothing when there is no skill: no tools, and nothing in the prompt.
    skill_tools, skill_section, skills = build_skills(
        enabled=SKILLS_ENABLED,
        dirs=SKILLS_DIRS,
        catalog_in_prompt=SKILLS_CATALOG_IN_PROMPT,
        body_token_limit=SKILLS_BODY_TOKEN_LIMIT,
        project_root=project_root,
    )
    if skills:
        console.print(
            f"[dim]Skills: {len(skills)} available (the catalog is loaded "
            f"on demand): {', '.join(skill.name for skill in skills)}[/dim]"
        )
        prompt = f"{prompt}\n\n{skill_section}"

    # The escape hatch of the MCP servers that hide their catalog behind
    # meta-tools.  They are always there: the model has to be able to
    # ask for a tool it cannot see, the way the skill tools are always
    # there.  A server that is not in tool-search mode contributes
    # nothing here - its tools are found by the retriever.
    mcp_always_on_tools = get_mcp_always_on_tools()

    if use_retriever:
        # ---- On-demand tool retrieval mode ----
        from agent_tool_retriever import create_agent_with_retriever

        console.print(f"[dim]Using on-demand tool retrieval (top_k={top_k})[/dim]")

        agent = create_agent_with_retriever(
            llm=llm,
            memory=chat_memory,
            system_prompt=prompt,
            max_iterations=MAX_ITERATIONS,
            similarity_top_k=top_k,
            callback_manager=callback_manager,
            agent_class=HITLFunctionAgent,
            tools=list(skill_tools) + mcp_always_on_tools,
        )
    else:
        # ---- Full / selected tool loading mode ----
        if tools is None:
            console.print("[dim]Loading ALL tools upfront (legacy mode)[/dim]")
            tools = _collect_all_tools()
        else:
            console.print(f"[dim]Loading {len(tools)} user-selected tools[/dim]")

        # The skill tools are always there: a skill is loaded on demand,
        # and the model cannot ask for one it cannot see.  The escape
        # hatch of the MCP servers is always there for the same reason.
        tools = list(tools) + skill_tools + mcp_always_on_tools

        agent = HITLFunctionAgent(
            tools=tools,
            llm=llm,
            max_iterations=MAX_ITERATIONS,
            memory=chat_memory,
            system_prompt=prompt,
            callback_manager=callback_manager,
        )

    # The agent needs to know the HITL and the context guard configuration.
    # It is applied here (and re-applied in main() when the CLI flags are
    # parsed) so the agent asks the human and waits for the answer, and so
    # the guard trims the prompt only when it was asked for.
    _apply_agent_config(agent)

    return agent


def _apply_agent_config(agent) -> None:
    """Apply the current HITL and context guard configuration to *agent*.

    The agent raises the question and waits for the answer; the
    ``EventConsumer`` prompts the user.

    The context guard is configured the same way: it trims the prompt only
    when it is enabled (``--context-guard-on``), and stands down otherwise.
    """
    if not isinstance(agent, HITLFunctionAgent):
        return
    agent.hitl_enabled = hitl_enabled
    agent.hitl_default_timeout = hitl_timeout
    agent.hitl_default_answer = hitl_default_answer
    agent.context_guard_enabled = context_guard_enabled
    agent.context_logging_enabled = context_logging_enabled


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args():
    parser = argparse.ArgumentParser(description="Torvalds AI Agent")

    # Mutually exclusive group for startup mode selection
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--full",
        action="store_true",
        help="Load all tools upfront instead of using on-demand retrieval",
    )
    mode.add_argument(
        "--select",
        action="store_true",
        help="Interactively select which tools to load before starting the agent",
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=SIMILARITY_TOP_K,
        help="Number of tools to retrieve per query (default: %(default)s)",
    )
    parser.add_argument(
        "--no-stats",
        action="store_true",
        help="Disable request statistics display",
    )
    parser.add_argument(
        "--no-events",
        action="store_true",
        help="Disable event streaming (legacy behavior)",
    )
    parser.add_argument(
        "--verbose-events",
        action="store_true",
        help="Enable verbose event logging",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        choices=VALID_LOG_LEVELS,
        default=config.get("logging.level", default=DEFAULT_LOG_LEVEL),
        help="Set logging verbosity level (default: %(default)s). "
             "Options: DEBUG, INFO, WARNING, ERROR, CRITICAL",
    )

    # --log-file, --log-dir, --log-max-size, --log-max-files, --log-symlink
    # The defaults come from the configuration file, which has already
    # been resolved against the environment variables — argparse only has
    # to validate them, exactly as it validates the variables today.
    add_logging_arguments(
        parser,
        defaults={
            "max_size": str(config.get("logging.max_size")),
            "max_files": str(config.get("logging.max_files")),
            "timestamp": config.get("logging.timestamp"),
        },
    )
    parser.add_argument(
        "--no-hitl",
        action="store_true",
        help="Disable Human-in-the-Loop (HITL) support",
    )
    parser.add_argument(
        "--hitl-method",
        type=str,
        choices=["console", "whiptail"],
        default=HITL_METHOD,
        help="HITL input method (default: %(default)s)",
    )
    parser.add_argument(
        "--hitl-timeout",
        type=int,
        default=HITL_TIMEOUT,
        help=(
            "HITL prompt timeout in seconds; -1 means no timeout — the agent "
            "waits for the user forever (default: %(default)s)"
        ),
    )
    parser.add_argument(
        "--hitl-default-answer",
        type=str,
        default=HITL_DEFAULT_ANSWER,
        help="Default fallback answer on HITL timeout (default: empty)",
    )
    parser.add_argument(
        "--hitl-no-runtime-toggle",
        action="store_true",
        help="Disable runtime HITL toggle commands (\\toggle-hitl, \\hitl-status, etc.)",
    )
    parser.add_argument(
        "--context-guard-on",
        action="store_true",
        help=(
            "Enable the context guard: trim the prompt to the model's context "
            "window, keeping the user request. Off by default."
        ),
    )
    parser.add_argument(
        "--no-context-log",
        action="store_true",
        help=(
            "Do not log the size of the prompt with every request to the "
            "model. On by default."
        ),
    )
    # ------------------------------------------------------------------
    # Project Management CLI flags (Step 05)
    # ------------------------------------------------------------------
    parser.add_argument(
        "--auto-scan",
        action="store_true",
        help="Auto-scan and configure projects on startup",
    )
    parser.add_argument(
        "--project-type",
        type=str,
        default=None,
        help="Override auto-detected project type (requires --auto-scan)",
    )
    parser.add_argument(
        "--project-path",
        type=str,
        default=None,
        help="Path to a project directory to load and work on. "
             "The agent will cd into this directory, auto-scan it, and register it.",
    )
    # ------------------------------------------------------------------
    # Runtime Prompt Injection CLI flags (Step 06)
    # ------------------------------------------------------------------
    parser.add_argument(
        "--no-prompt-injection",
        action="store_true",
        help="Disable dynamic prompt injection (use static system prompt)",
    )
    parser.add_argument(
        "--prompt-template",
        type=str,
        default="",
        help="Path to custom prompt template file",
    )
    parser.add_argument(
        "--no-tool-recommendations",
        action="store_true",
        help="Disable tool recommendations in dynamic prompts",
    )
    parser.add_argument(
        "--force-project",
        type=str,
        default=None,
        help="Force a specific project name for prompt context",
    )
    # ------------------------------------------------------------------
    # Chat History Manager CLI flags (Step 10)
    # ------------------------------------------------------------------
    parser.add_argument(
        "--no-chat-history",
        action="store_true",
        help="Do not persist the chat history - run with an in-memory store only (deprecated)",
    )
    parser.add_argument(
        "--no-session-select",
        action="store_true",
        help="Skip the interactive startup session selection",
    )
    parser.add_argument(
        "--write-default-config",
        action="store_true",
        help="Write a commented configuration file with every setting and "
             "its default, and exit",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# HITL Command Handler
# ---------------------------------------------------------------------------

async def handle_hitl_command(cmd: str) -> Optional[str]:
    """
    Handle HITL interactive commands.

    Args:
        cmd: The command string to process.

    Returns:
        Response message if it was a HITL command, None otherwise.
    """
    if hitl_toggle.is_hitl_command(cmd):
        result = await hitl_toggle.process_command(cmd)
        if result:
            # Also update the human_loop_handler's enable_hitl flag
            human_loop_handler.enable_hitl = hitl_toggle.is_enabled
            return result
    return None


# ---------------------------------------------------------------------------
# Runtime
# ---------------------------------------------------------------------------

async def prompt_handler(cmd: str, agent: FunctionAgent, enable_stats: bool = True, event_consumer: Optional[EventConsumer] = None):
    """
    Process a single command through the agent.

    Uses event streaming to provide real-time feedback and spinner control.

    Args:
        cmd: User input string
        agent: FunctionAgent instance
        enable_stats: Whether to collect and return statistics
        event_consumer: Optional pre-configured EventConsumer (for HITL integration)

    Returns:
        tuple: (response_text, stats) if enable_stats else (response_text, None)
    """
    stats_handler = None

    # Build callback manager with HITL handler
    callback_handlers = []

    if enable_stats:
        request_id = str(uuid.uuid4())[:8]
        stats_handler = RequestStatsHandler(request_id=request_id, user_query=cmd)
        callback_handlers.append(stats_handler)

    # Add HITL handler to callback manager
    callback_handlers.append(human_loop_handler)

    callback_manager = CallbackManager(callback_handlers)

    # The LLM's own callback_manager is the one LlamaIndex actually uses
    # (llm_chat_callback resolves it from the LLM instance). Passing
    # callback_manager to agent.run() is silently dropped by pydantic, so the
    # handler would never receive an event and every metric would stay 0.
    bind_callback_manager(agent, callback_manager)

    # Feed tool calls into the stats handler from the workflow event stream
    # (LlamaIndex never emits CBEventType.FUNCTION_CALL).
    if event_consumer is not None:
        event_consumer.set_stats_handler(stats_handler)
        event_consumer.set_human_loop_handler(human_loop_handler)

    # Keep the agent's configuration in sync with the runtime toggle so
    # the agent only asks when HITL is enabled.
    _apply_agent_config(agent)
    agent.hitl_enabled = human_loop_handler._is_hitl_enabled()

    try:
        chat_memory = get_memory_buffer()
        increment_session_commands()

        # Inject project context into agent memory before each query (Step 05)
        project_context = build_project_context()
        if project_context:
            chat_memory.put(ChatMessage(content=f"CONTEXT: {project_context}"))

        # Create workflow handler
        workflow_handler = agent.run(
            cmd,
            memory=chat_memory,
            max_iterations=MAX_ITERATIONS,
            callback_manager=callback_manager,
        )

        # Use event consumer for real-time feedback
        if event_consumer is None:
            state_handler = StateHandler()
            event_consumer = EventConsumer(
                spinner_controller=spinner_controller,
                state_handler=state_handler,
                console=console,
                verbose=ENABLE_VERBOSE_EVENTS,
                stats_handler=stats_handler,
                human_loop_handler=human_loop_handler,
            )
        else:
            # The shared consumer is reused across requests; make sure it
            # points at the handler for *this* request.
            event_consumer.set_stats_handler(stats_handler)

        # Wire event consumer into human loop handler
        human_loop_handler.event_consumer = event_consumer

        result = await event_consumer.consume_events(workflow_handler, cmd)

        # The answer is rendered for the operator: the text of the model,
        # and — when it wrote none — the fact that it wrote none, with the
        # thinking it left behind.  ``str(result)`` returned the text and
        # nothing else, so a turn that carried only a thinking reached the
        # screen as an empty string.
        response_text = to_answer_string(result)
        if not response_text:
            response_text = NO_ANSWER

        if stats_handler:
            stats = stats_handler.finalize()
            return response_text, stats

        return response_text, None

    except Exception as e:
        from agent_cache_system import log_error
        from components.llm_errors import (
            describe,
            log_failure,
            provider_of_the_llm,
        )

        # The traceback goes to the log; the chat gets a message that
        # says what actually went wrong.  A traceback in the chat shows
        # the frames of the agent and hides the failure of the server.
        log_failure(e)
        log_error(str(e))

        message = describe(e, provider_of_the_llm(getattr(agent, "llm", None)))

        if stats_handler:
            stats = stats_handler.finalize()
            stats.errors.append(str(e))
            return message, stats

        return message, None


def render_help_text(
    chat_history_enabled: bool = True,
    runtime_toggle_enabled: bool = True,
) -> str:
    """
    Print the help screen listing every available command.

    The command list is produced by the central command registry and filtered
    by the feature flags that are active in this session, so the help screen
    never advertises a command that is currently disabled.

    Args:
        chat_history_enabled: Whether the Chat History Manager is active.
        runtime_toggle_enabled: Whether the HITL runtime toggle is active.

    Returns:
        str: The plain-text help screen that was printed.
    """
    options = HelpOptions(
        hitl=runtime_toggle_enabled,
        chat_history=chat_history_enabled,
        project_manager=True,
        tui=False,
    )
    text = build_help_text(options)
    console.print(Markdown(f"```text\n{text}```"))
    return text


def render_stats_summary(summary: dict) -> None:
    """Render the stats summary table."""
    if "message" in summary:
        console.print(f"[dim]{summary['message']}[/dim]")
        return

    from rich.table import Table
    from rich.panel import Panel

    table = Table(show_header=False, box=None, padding=(0, 1))
    table.add_column("Metric", style="dim cyan")
    table.add_column("Value", style="bold white")

    table.add_row("📊 Total Requests", str(summary.get("total_requests", 0)))
    table.add_row("🔢 Total Tokens", f"{summary.get('total_tokens', 0):,}")
    table.add_row("🔁 Total LLM Calls", f"{summary.get('total_llm_calls', 0):,}")
    table.add_row("🛠️ Total Tool Calls", f"{summary.get('total_tool_calls', 0):,}")
    table.add_row(
        "📈 Avg Tokens/Request",
        f"{summary.get('avg_tokens_per_request', 0):,.1f}",
    )
    table.add_row(
        "⏱️ Avg Duration",
        f"{summary.get('avg_duration_ms', 0):,.1f}ms",
    )
    table.add_row(
        "🔁 Avg LLM Calls/Request",
        f"{summary.get('avg_llm_calls_per_request', 0):,.1f}",
    )
    table.add_row("⚠️ Total Errors", str(summary.get("total_errors", 0)))

    panel = Panel(
        table,
        title="[bold yellow]📊 Request Statistics Summary[/bold yellow]",
        border_style="yellow",
        padding=(1, 1),
    )
    console.print(panel)


async def main():
    # Set up signal handlers before anything else
    _setup_signal_handlers()

    args = parse_args()

    if args.write_default_config:
        # The operator asked for a template.  Nothing else happens: this
        # is not a run of the agent.
        try:
            written = config.write_default()
        except FileExistsError as exc:
            # The file is there, and it holds the operator's own
            # settings.  It is not thrown away.
            console.print(f"[yellow]{exc}[/yellow]")
            sys.exit(2)
        console.print(
            f"[green]The configuration template was written to {written}[/green]"
        )
        console.print(
            "[dim]Uncomment a line and change the value to make it yours.[/dim]"
        )
        return

    # The file-logging configuration is resolved **once**, after the
    # arguments are parsed: the flags win over the environment, and the
    # environment wins over the defaults.  Without --log-file (and without
    # TORVALDS_LOG_FILE) the resolution returns None and the agent logs
    # to stderr exactly as it does today.
    # The flag wins over the environment variable, and the environment
    # variable wins over the configuration file.
    log_file = config.flag("logging.file", args.log_file) if args.log_file else config.get("logging.file")
    log_dir = config.flag("logging.dir", args.log_dir) if args.log_dir else config.get("logging.dir")
    log_symlink = config.flag("logging.symlink", args.log_symlink) if args.log_symlink else config.get("logging.symlink")

    file_config = resolve_config(
        log_file=log_file,
        log_dir=log_dir,
        max_size=args.log_max_size,
        max_files=args.log_max_files,
        symlink=log_symlink,
    )

    # Apply logging configuration from CLI argument (reconfigures if different from default)
    configure_logging(args.log_level, file_config, args.log_timestamp)

    # Determine if stats are enabled (CLI flag overrides env var)
    stats_enabled = STATS_ENABLED and not args.no_stats

    # Determine if event streaming is enabled
    events_enabled = ENABLE_EVENT_STREAMING and not args.no_events
    verbose_events = ENABLE_VERBOSE_EVENTS or args.verbose_events

    # HITL configuration (CLI overrides env vars)
    global hitl_enabled, hitl_method, hitl_timeout, hitl_default_answer

    hitl_enabled = HITL_ENABLED and not args.no_hitl
    hitl_method = args.hitl_method
    hitl_timeout = args.hitl_timeout
    hitl_default_answer = args.hitl_default_answer
    runtime_toggle_enabled = HITL_RUNTIME_TOGGLE and not args.hitl_no_runtime_toggle

    # Context guard configuration (the CLI flag enables it, the environment
    # variable can do the same).  The guard is off by default.
    global context_guard_enabled

    context_guard_enabled = CONTEXT_GUARD_ENABLED or args.context_guard_on

    # The size of the prompt is logged with every request to the model.
    global context_logging_enabled

    context_logging_enabled = CONTEXT_SIZE_LOGGING_ENABLED and not args.no_context_log

    # Chat History Manager enabled (Step 10)
    chat_history_enabled = not args.no_chat_history
    if not chat_history_enabled:
        console.print(
            "[yellow]--no-chat-history is deprecated: the chat history is no longer "
            "the legacy single-session buffer. The flag now means 'persist nothing' "
            "and the conversation runs in memory only.[/yellow]"
        )

    # Update global HITL components with CLI values
    hitl_toggle._enabled = hitl_enabled
    human_loop_handler.enable_hitl = hitl_enabled
    human_loop_handler.input_method = hitl_method
    human_loop_handler.default_timeout = hitl_timeout
    # The CLI default answer must reach the handler as well, otherwise the
    # timeout fallback ignores --hitl-default-answer (defect #6).
    human_loop_handler.default_answer = hitl_default_answer

    # Re-initialize input modules based on method
    if hitl_method == "whiptail":
        human_loop_handler.whiptail_input = WhiptailInputModule()
    else:
        human_loop_handler.console_input = ConsoleInputModule(console)

    # ------------------------------------------------------------------
    # Runtime Prompt Injection configuration (Step 06)
    # ------------------------------------------------------------------
    global PROMPT_INJECTION_ENABLED, INCLUDE_TOOL_RECOMMENDATIONS, prompt_engine, PROMPT_TEMPLATE_PATH

    prompt_injection_enabled = PROMPT_INJECTION_ENABLED and not args.no_prompt_injection
    include_recommendations = INCLUDE_TOOL_RECOMMENDATIONS and not args.no_tool_recommendations

    # Re-initialize prompt engine with CLI overrides
    if args.prompt_template:
        PROMPT_TEMPLATE_PATH = args.prompt_template

    custom_template = _load_custom_template(PROMPT_TEMPLATE_PATH)
    prompt_engine = PromptTemplateEngine(
        workspace_path=".",
        system_prompt_template=custom_template,
        include_tool_recommendations=include_recommendations,
        include_custom_instructions=True,
    )

    # The configuration file is created when it is not there: the agent
    # writes the template, every setting of it is a comment, and the
    # operator gets a starting point to edit.  Nothing is overwritten,
    # and a home directory that cannot be written to is not a reason to
    # stop.
    config.ensure_default()

    console.print("[cyan]Torvalds AI Agent[/cyan]")
    console.print(f"[dim]Model: {MODEL} | Max iterations: {MAX_ITERATIONS}[/dim]")
    console.print(f"[dim]Logging: {args.log_level}[/dim]")
    if config.present:
        console.print(f"[dim]Config file: {config.path}[/dim]")
    else:
        console.print(
            f"[dim]Config file: none at {config.path} — the defaults are used[/dim]"
        )
    if config.created is not None:
        console.print(
            f"[dim]The configuration template was created at {config.created} — "
            f"every setting in it is commented out, so the defaults are used[/dim]"
        )
    if file_config is not None:
        console.print(
            f"[dim]Log file: {file_config.log_file} "
            f"(rotated at {file_config.max_bytes} bytes, "
            f"{file_config.backup_count} generations kept)[/dim]"
        )
    if stats_enabled:
        console.print(
            f"[dim]Stats: enabled (format={STATS_FORMAT}, verbose={'on' if STATS_VERBOSE else 'off'})[/dim]"
        )
    else:
        console.print("[dim]Stats: disabled[/dim]")
    console.print(
        f"[dim]Event streaming: {'enabled' if events_enabled else 'disabled'}[/dim]"
    )
    console.print(
        f"[dim]HITL: {'enabled' if hitl_enabled else 'disabled'} "
        f"(method={hitl_method}, timeout={describe_timeout(hitl_timeout)})[/dim]"
    )
    console.print(
        f"[dim]Prompt injection: {'enabled' if prompt_injection_enabled else 'disabled'}"
        f" (recommendations={'on' if include_recommendations else 'off'})[/dim]"
    )
    console.print(
        f"[dim]Context guard: {'enabled' if context_guard_enabled else 'disabled'}[/dim]"
    )

    # ------------------------------------------------------------------
    # Project Path handling (Step 07) - Load a specific project
    # ------------------------------------------------------------------
    # The path of the project the agent works in.  The skills of the
    # project are the ones under the ``.torvalds/skills`` folder of that
    # path, and they win over the skills of the operator — the rule is
    # the same for a third-party repository, and it does not depend on
    # what the repository is.  A repository that carries a ``skills``
    # folder of its own is read as well, and the folder of the agent
    # does not stand in its way.
    project_root = (
        Path(args.project_path).resolve() if args.project_path else Path.cwd()
    )

    if args.project_path:
        project_path = project_root

        if not project_path.exists():
            console.print(f"[red]Error: Project path does not exist: {project_path}[/red]")
            from agent_cache_system import end_session
            end_session()
            sys.exit(1)

        if not project_path.is_dir():
            console.print(f"[red]Error: Project path is not a directory: {project_path}[/red]")
            from agent_cache_system import end_session
            end_session()
            sys.exit(1)

        # Change working directory to the project path
        os.chdir(str(project_path))
        console.print(f"[green]Working directory changed to: {project_path}[/green]")

        # Re-initialize prompt engine with the new workspace path
        custom_template = _load_custom_template(PROMPT_TEMPLATE_PATH)
        prompt_engine = PromptTemplateEngine(
            workspace_path=str(project_path),
            system_prompt_template=custom_template,
            include_tool_recommendations=include_recommendations,
            include_custom_instructions=True,
        )

        # Auto-scan and register the project using load_project()
        console.print("[dim]Scanning and registering project...[/dim]")
        import json
        load_result_str = load_project(
            path=str(project_path),
            force=True,
        )
        load_result = json.loads(load_result_str)

        if load_result.get("status") == "loaded" and "project" in load_result:
            proj = load_result["project"]
            console.print(f"[green]Project loaded: {proj.get('name', 'unknown')} ({proj.get('type', 'Unknown')})[/green]")
            console.print(f"[dim]Path: {proj.get('path', 'N/A')}[/dim]")
            if proj.get("git_repo"):
                console.print(f"[dim]Git branch: {proj.get('git_branch', 'N/A')}[/dim]")
        else:
            console.print("[yellow]Warning: Could not detect project type[/yellow]")

        # Show project context status
        ctx = build_project_context(str(project_path))
        if ctx:
            console.print(f"[dim]Project context: {ctx.strip()}[/dim]")
        else:
            console.print("[dim]No projects configured in workspace[/dim]")

    elif args.auto_scan:
        # ------------------------------------------------------------------
        # Project Management initialization (Step 05)
        # ------------------------------------------------------------------
        console.print("[dim]Auto-scanning for projects...[/dim]")
        initialize_project_management(
            auto_scan=True,
            override_project_type=args.project_type,
        )
        # Show project context status
        ctx = build_project_context()
        if ctx:
            console.print(f"[dim]Project context: {ctx.strip()}[/dim]")
        else:
            console.print("[dim]No projects configured in workspace[/dim]")

    # The folder of the local skills of the project is created here, and
    # it is kept out of git: the procedures of a project are local, and
    # the folder has to be there when a skill is copied into it.  The
    # project manager does it.
    console.print(f"[dim]{ensure_project_skills_folder(str(project_root))}[/dim]")

    # Show active project if prompt injection is enabled
    if prompt_injection_enabled and prompt_engine:
        active_project = prompt_engine.config.get_all_projects()
        if active_project:
            console.print(f"[dim]Active projects: {len(active_project)} registered[/dim]")

    console.print("[dim]Type '\\help' to list all available commands.[/dim]")
    console.print("[dim]Type '\\projects' to list registered projects.[/dim]")
    console.print(
        "[dim]Type '\\$' alone to enter shell mode - the shell, without the model.[/dim]"
    )
    console.print("[dim]Type '\\exit' or '\\quit' to terminate.[/dim]")
    console.print("[dim]Type '\\stats' to view statistics summary.[/dim]")
    if chat_history_enabled:
        console.print("[dim]Type '\\chat-sessions' to list chat sessions.[/dim]")
        console.print("[dim]Type '\\chat-select <id>' to switch sessions.[/dim]")
        console.print("[dim]Type '\\chat-info' to show the active session.[/dim]")
        console.print("[dim]Type '\\chat-user' to show or change your own settings.[/dim]")
    if runtime_toggle_enabled:
        console.print("[dim]Type '\\hitl-status' to check HITL status.[/dim]")
        console.print("[dim]Type '\\toggle-hitl' to enable/disable HITL at runtime.[/dim]")
    console.print("[dim]Press Ctrl+C to exit gracefully.[/dim]\n")

    # ------------------------------------------------------------------
    # Chat History Manager initialization (Step 10)
    # ------------------------------------------------------------------
    if chat_history_enabled:
        try:
            console.print("[dim]Initializing chat history manager...[/dim]")
            manager = initialize_chat_manager()
            if manager.is_degraded:
                console.print(
                    "[yellow]The chat database is unreachable - running in local "
                    "fallback mode. The history is not shared with other machines."
                    "[/yellow]"
                )
            active = manager.get_active_session()
            if active:
                console.print(
                    f"[dim]Chat session: {active.session_name} "
                    f"({active.session_type.value})[/dim]"
                )

            if not args.no_session_select:
                console.print("[cyan]Session selection:[/cyan]")
                select_startup_session(
                    input_func=lambda prompt="": console.input(prompt),
                    output_func=lambda text: console.print(text),
                )
                selected = manager.get_active_session()
                if selected:
                    console.print(f"[green]Active chat session: {selected.session_name}[/green]")
        except Exception as e:
            console.print(f"[yellow]Chat history manager unavailable: {e}[/yellow]")
            console.print("[dim]Falling back to the legacy single-session chat memory.[/dim]")

    # Start a cache session
    start_session()

    # Build system prompt with project context
    system_prompt = build_system_prompt(force_project=args.force_project)

    # -----------------------------------------------------------------------
    # Startup mode decision: default (retriever) | --full | --select
    # -----------------------------------------------------------------------
    selected_tools: Optional[List[FunctionTool]] = None

    if args.select:
        # ---- Interactive tool selection mode ----
        from agent_tool_selection import select_tools_interactively

        selected_tools = select_tools_interactively()

        if not selected_tools:
            console.print("[yellow]No tools selected. Exiting.[/yellow]")
            from agent_cache_system import end_session
            end_session()
            console.print("[yellow]Goodbye![/yellow]")
            return

        console.print(
            f"[green]Starting agent with {len(selected_tools)} selected tool(s)...[/green]"
        )

    # Create agent
    agent = create_agent(
        use_retriever=not args.full and not args.select,
        top_k=args.top_k,
        system_prompt=system_prompt,
        tools=selected_tools,
        project_root=project_root,
    )

    # Create shared EventConsumer instance
    state_handler = StateHandler()
    event_consumer = EventConsumer(
        spinner_controller=spinner_controller,
        state_handler=state_handler,
        console=console,
        verbose=verbose_events,
        hitl_timeout=hitl_timeout,
        hitl_default_answer=hitl_default_answer,
        hitl_enabled=hitl_enabled,
        human_loop_handler=human_loop_handler,
    )

    # The shell of the classic console: the operator's own route to the
    # command line, with no request to the model and no tool call.  It is
    # the same library the multi-window console draws, and here it is given
    # the line of the console instead of the two panes.
    shell = CliShellMode(console, start_dir=os.getcwd())

    while True:
        try:
            # The line being typed belongs to the shell while it holds it,
            # and the prompt says which of the two lines this is.
            cmd = console.input(
                shell.prompt if shell.active else "[green]>>> [/green]"
            ).strip()
        except EOFError:
            # Handle EOF (e.g., piped input ends)
            console.print("\n[yellow]EOF received, shutting down...[/yellow]")
            from agent_cache_system import end_session
            end_session()
            _shutdown_chat_manager()
            console.print("[yellow]Goodbye![/yellow]")
            break
        except KeyboardInterrupt:
            # Handle Ctrl+C during input
            console.print("\n[yellow]Interrupted, shutting down...[/yellow]")
            from agent_cache_system import end_session
            end_session()
            _shutdown_chat_manager()
            console.print("[yellow]Goodbye![/yellow]")
            break

        # The shell is asked before the console, because the two of them
        # share the word: "\exit" gives the console back while the shell
        # holds the line, and it ends the run at the console.  A line that
        # merely carries the word is a line of the shell, or a request.
        if shell.active:
            await shell.handle_line(cmd)
            continue

        if shell.handle_console_line(cmd):
            continue

        if cmd.lower() in ("\\exit", "\\quit"):
            from agent_cache_system import end_session
            end_session()
            _shutdown_chat_manager()
            console.print("[yellow]Goodbye![/yellow]")
            break

        if is_help_command(cmd):
            # Show the help screen with every available command
            render_help_text(
                chat_history_enabled=chat_history_enabled,
                runtime_toggle_enabled=runtime_toggle_enabled,
            )
            continue

        if cmd.lower() == "\\stats":
            # Show statistics summary
            summary = get_stats_summary()
            render_stats_summary(summary)
            continue

        name, _, argument = cmd.partition(" ")
        if name.lower() == "\\config":
            # The effective configuration and where every value came
            # from — and, with an argument, a change of the file:
            # "\\config <setting> <value>" writes the value into it.
            handle_config(config, argument.strip(), console)
            continue

        if cmd.lower() == "\\hitl-status" and runtime_toggle_enabled:
            # Show HITL status
            status_info = hitl_toggle.status_sync()
            hitl_stats = event_consumer.get_hitl_stats()
            console.print(f"\n[cyan]HITL Status:[/cyan]")
            console.print(f"  Enabled: {'🟢 YES' if status_info['enabled'] else '🔴 NO'}")
            console.print(f"  Method: {hitl_method}")
            console.print(f"  Timeout: {describe_timeout(hitl_timeout)}")
            console.print(f"  Questions asked: {hitl_stats['question_count']}")
            console.print(f"  Timeouts: {hitl_stats['timeout_count']}")
            console.print(f"  Toggle count: {status_info['toggle_count']}")
            continue

        if is_question_command(cmd):
            # A predefined HITL question: the operator is asked, the
            # answer comes back, and it is processed.  No tool is run and
            # the model is not called — the command tests the HITL path
            # itself.
            report = await run_question_command(
                cmd,
                event_consumer,
                hitl_enabled=human_loop_handler.is_hitl_enabled(),
            )
            if report:
                console.print(Markdown(report))
            continue

        if not cmd:
            continue

        # Check for project management commands
        if is_project_command(cmd):
            try:
                project_response = handle_project_command_markdown(cmd)
            except Exception as e:
                project_response = f"# Project Command\n\n**Error:** {e}"
            if project_response:
                console.print(Markdown(project_response))
            continue

        # Check for MikroTik RouterOS commands
        if is_mikrotik_command(cmd):
            try:
                mikrotik_response = await handle_mikrotik_command(cmd)
            except Exception as e:
                mikrotik_response = f"**Error:** {e}"
            if mikrotik_response:
                console.print(Markdown(mikrotik_response))
            continue

        # Check for the web commands - the search and the session, without the model
        if is_web_command(cmd):
            try:
                web_response = await handle_web_command(cmd)
            except Exception as e:
                web_response = f"**Error:** {e}"
            if web_response:
                console.print(Markdown(web_response))
            continue

        # Check for chat session commands (Step 10)
        if chat_history_enabled and is_chat_command(cmd):
            try:
                chat_response = handle_chat_command(cmd)
            except Exception as e:
                chat_response = f"Error: {e}"
            if chat_response:
                # The content of a session is arbitrary text — what the
                # operator typed and what the model answered.  It is
                # printed verbatim, so Rich does not eat it.
                print_verbatim(console, chat_response)
            continue

        # Check for HITL commands (only if runtime toggle is enabled)
        hitl_response = None
        if runtime_toggle_enabled:
            hitl_response = await handle_hitl_command(cmd)
        if hitl_response:
            console.print(f"[cyan]{hitl_response}[/cyan]")
            continue

        # Use the global spinner controller
        spinner_controller.start()
        try:
            response, stats = await prompt_handler(
                cmd, agent, enable_stats=stats_enabled, event_consumer=event_consumer
            )
        except Exception as e:
            response = f"[red]Error: {e}[/red]"
            stats = None
        finally:
            spinner_controller.stop()

        console.rule("[blue]Agent Response[/blue]")
        console.print(Markdown(response))
        console.rule()

        # Render stats if enabled and available
        if stats_enabled and stats:
            stats_renderer.render(stats)

            # Persist stats to cache if configured
            if STATS_PERSIST:
                save_request_stats(stats.to_dict())


if __name__ == "__main__":
    asyncio.run(main())