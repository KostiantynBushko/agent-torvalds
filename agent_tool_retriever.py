"""
Tool Retriever - On-demand tool loading for the Torvalds Agent.

This module implements lazy loading of tools using Llama Index's
ObjectIndex. Tools are indexed and retrieved semantically based
on the user's query, reducing context window pollution.

Category: Infrastructure
Retriever Keywords: retriever, tool loading, lazy, vector index, semantic
"""
import logging
from typing import Callable, List, Optional

from llama_index.core import Settings, VectorStoreIndex
from llama_index.core.callbacks import CallbackManager
from llama_index.core.objects import ObjectIndex, ObjectRetriever
from llama_index.core.tools import FunctionTool
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.embeddings.ollama import OllamaEmbedding
import sys

from components.ollama_config import get_ollama_base_url

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The retriever that writes down what it handed out
# ---------------------------------------------------------------------------

class RecordingObjectRetriever(ObjectRetriever):
    """The retriever of the tools, and a note of what it handed out.

    The agent asks the retriever for the tools of every question, and
    the tools it gets are the tools it holds **for that question**.
    Nobody is told: the console shows the tools that are loaded, and it
    cannot show them when nobody wrote them down.

    The recorder writes them down.  It changes nothing of the work of
    the retriever: the same tools come out of it, in the same order.

    A recorder that breaks must not break the run: the tools are what
    the agent works with, and a note that cannot be written is a note
    that is lost.
    """

    def __init__(
        self,
        *args,
        on_retrieve: Optional[Callable[[List[FunctionTool]], None]] = None,
        **kwargs,
    ) -> None:
        """
        Args:
            *args: The arguments of the retriever it wraps.
            on_retrieve: Called with the tools it handed out.
            **kwargs: The keyword arguments of the retriever it wraps.
        """
        super().__init__(*args, **kwargs)
        self._on_retrieve = on_retrieve

    def _record(self, tools: List[FunctionTool]) -> None:
        """Write down the tools that were handed out.

        Args:
            tools: The tools the retriever returned.
        """
        if self._on_retrieve is None:
            return
        try:
            self._on_retrieve(list(tools))
        except Exception as e:  # a broken observer must not break the run
            logger.warning(f"The tools the retriever handed out are lost: {e}")

    def retrieve(self, str_or_query_bundle) -> List[FunctionTool]:
        """Retrieve the tools of a query, and write them down.

        Args:
            str_or_query_bundle: The query.

        Returns:
            The tools of the query.
        """
        tools = super().retrieve(str_or_query_bundle)
        self._record(tools)
        return tools

    async def aretrieve(self, str_or_query_bundle) -> List[FunctionTool]:
        """Retrieve the tools of a query, and write them down.

        Args:
            str_or_query_bundle: The query.

        Returns:
            The tools of the query.
        """
        tools = await super().aretrieve(str_or_query_bundle)
        self._record(tools)
        return tools


# Configure Ollama embedding model. The endpoint follows the same
# TORVALDS_OLLAMA_HOST / OLLAMA_HOST rules as the chat model.
Settings.embed_model = OllamaEmbedding(
    model_name="nomic-embed-text",
    base_url=get_ollama_base_url(),
)


def collect_tools(
    include_cache_tools: bool = True,
    include_math_tools: bool = True,
    include_git_tools: bool = True,
    include_os_tools: bool = True,
    include_linux_tools: bool = True,
    include_github_tools: bool = True,
    include_db_tools: bool = True,
    include_apt_tools: bool = True,
    include_windows_tools: bool = True,
    include_xlsx_tools: bool = True,
    include_data_analysis_tools: bool = True,
    include_project_manager_tools: bool = True,  # NEW: Step 05
    include_mikrotik_tools: bool = True,  # NEW: MikroTik RouterOS toolkit
    include_shodan_tools: bool = True,  # NEW: Shodan internet-exposure toolkit
    include_mcp_tools: bool = True,  # NEW: Model Context Protocol toolkit
    include_project_rag_tools: bool = True,  # the retrieval of the agent's own project
) -> list:
    """
    Collect the tools of every toolkit, without indexing them.

    The retriever indexes these tools, and the multi-window console names
    them in its telemetry panel.  The inventory is therefore a thing of
    its own and not a side effect of building the index: a caller that
    needs to know what the agent can reach asks for the list instead of
    reading it out of the index.

    Args:
        include_*_tools: Flags to enable/disable entire toolkit categories.

    Returns:
        list: The tools of every enabled toolkit.
    """
    # -----------------------------------------------------------------------
    # 1. Collect all tool definitions from each toolkit
    # -----------------------------------------------------------------------
    all_tools: list[FunctionTool] = []

    # The math toolkit lives in ``toolkits/`` and is optional.  It is
    # imported behind a guard so that a missing toolkit degrades
    # gracefully instead of breaking the agent boot.
    if include_math_tools:
        try:
            from toolkits.math_toolkit.agent_math_toolkit import (
                get_all_tools as _get_math,
            )
            all_tools.extend(_get_math())
        except ImportError:
            # The math toolkit is optional - skip it when it is not installed.
            pass

    # The Git toolkit lives in ``toolkits/`` and is optional.  It is
    # imported behind a guard so that a missing toolkit degrades
    # gracefully instead of breaking the agent boot.
    if include_git_tools:
        try:
            from toolkits.git_toolkit.agent_git_toolkit import (
                get_all_tools as _get_git,
            )
            all_tools.extend(_get_git())
        except ImportError:
            # The Git toolkit is optional - skip it when it is not installed.
            pass

    if include_os_tools:
        # The OS toolkit lives in ``toolkits/`` and is optional.  A
        # broken or absent toolkit must never break the retriever.
        try:
            from toolkits.os_toolkit.agent_os_toolkit import (
                get_all_tools as _get_os,
            )
            all_tools.extend(_get_os())
        except ImportError:
            # The OS toolkit is optional - skip it when it is not installed.
            pass

    if include_linux_tools and sys.platform.startswith("linux"):
        # The Linux toolkit lives in ``toolkits/`` and is optional.  A
        # broken or absent toolkit must never break the retriever.
        try:
            from toolkits.linux_toolkit.agent_linux_toolkit import (
                get_all_tools as _get_linux,
            )
            all_tools.extend(_get_linux())
        except ImportError:
            # The Linux toolkit is optional - skip it when it is not installed.
            pass

    if include_github_tools:
        # The GitHub toolkit lives in ``toolkits/`` and is optional.  A
        # broken or absent toolkit must never break the retriever.
        try:
            from toolkits.github_toolkit.agent_github_toolkit import (
                get_all_tools as _get_github,
            )
            all_tools.extend(_get_github())
        except ImportError:
            # The GitHub toolkit is optional - skip it when it is not installed.
            pass

    if include_db_tools:
        # The DB toolkit lives in ``toolkits/`` and is optional.  It can
        # fail to import for two reasons: the database drivers are not
        # installed (``ImportError``), and its configuration file -
        # ``db_toolkit_config.yaml``, which it reads at import time - is
        # missing or malformed.  Neither may break the retriever.
        try:
            from toolkits.db_toolkit.agent_db_toolkit import (
                get_all_tools as _get_db,
            )
            all_tools.extend(_get_db())
        except Exception:
            # The DB toolkit is optional - skip it when it is not available.
            pass

    if include_apt_tools:
        # The APT toolkit lives in ``toolkits/`` and is optional.  A
        # broken or absent toolkit must never break the retriever.
        try:
            from toolkits.apt_toolkit.agent_apt_toolkit import (
                get_all_tools as _get_apt,
            )
            all_tools.extend(_get_apt())
        except ImportError:
            # The APT toolkit is optional - skip it when it is not installed.
            pass

    if include_cache_tools:
        from agent_cache_system import get_all_tools as _get_cache
        all_tools.extend(_get_cache())

    if include_windows_tools and sys.platform.startswith("win"):
        # The Windows toolkit lives in ``toolkits/`` and is optional.  A
        # broken or absent toolkit must never break the retriever.
        try:
            from toolkits.windows_toolkit.agent_windows_toolkit import (
                get_all_tools as _get_windows,
            )
            all_tools.extend(_get_windows())
        except ImportError:
            # The Windows toolkit is optional - skip it when it is not installed.
            pass

    # -----------------------------------------------------------------------
    # 2. Excel & Data Analysis toolkits
    # -----------------------------------------------------------------------
    if include_xlsx_tools:
        # The Excel toolkit lives in ``toolkits/`` and is optional.  It can
        # fail to import for one reason: ``openpyxl``, the Excel file
        # format, is not installed.  That must never break the retriever.
        try:
            from toolkits.xlsx_toolkit.agent_xlsx_toolkit import (
                get_all_tools as _get_xlsx,
            )
            all_tools.extend(_get_xlsx())
        except ImportError:
            # The Excel toolkit is optional - skip it when it is not installed.
            pass

    if include_data_analysis_tools:
        # The data analysis toolkit lives in ``toolkits/`` and is optional.
        # It can fail to import for one reason: ``pandas`` - and the
        # ``numpy`` it is built on - is not installed.  That must never
        # break the retriever.
        try:
            from toolkits.data_analysis_toolkit.agent_data_analysis_toolkit import (
                get_all_tools as _get_analysis,
            )
            all_tools.extend(_get_analysis())
        except ImportError:
            # The data analysis toolkit is optional - skip it when it is not installed.
            pass

    # -----------------------------------------------------------------------
    # 3. Project Manager toolkit (Step 05)
    # -----------------------------------------------------------------------
    if include_project_manager_tools:
        try:
            from project_manager.agent_project_manager_toolkit import get_all_tools as _get_pm
            all_tools.extend(_get_pm())
        except ImportError:
            # Project manager toolkit not available — skip gracefully
            pass

    # -----------------------------------------------------------------------
    # 3b. MikroTik RouterOS toolkit
    # -----------------------------------------------------------------------
    # The toolkit needs the optional 'asyncssh' dependency.  It is imported
    # behind a guard so that a missing dependency degrades gracefully
    # instead of breaking the agent boot.
    if include_mikrotik_tools:
        try:
            from toolkits.mikrotik_routeros.agent_mikrotik_toolkit import (
                get_all_tools as _get_mikrotik,
            )
            all_tools.extend(_get_mikrotik())
        except ImportError:
            # MikroTik toolkit not available — skip gracefully
            pass

    # -----------------------------------------------------------------------
    # 3c. Shodan toolkit
    # -----------------------------------------------------------------------
    # The toolkit drives the external 'shodan' CLI.  It is imported behind a
    # guard so that a missing dependency degrades gracefully instead of
    # breaking the agent boot.  Only the read-only tools are exposed unless
    # TORVALDS_SHODAN_ALLOW_MUTATING is set.
    if include_shodan_tools:
        try:
            from toolkits.shodan_toolkit.agent_shodan_toolkit import (
                get_all_tools as _get_shodan,
            )
            all_tools.extend(_get_shodan())
        except ImportError:
            # Shodan toolkit not available - skip gracefully
            pass

    # -----------------------------------------------------------------------
    # 3d. Model Context Protocol toolkit
    # -----------------------------------------------------------------------
    # The toolkit talks to the MCP servers of the operator.  It is imported
    # behind a guard, and a server that is not running is a warning and
    # not a failed boot - the adapter handles that itself.
    if include_mcp_tools:
        try:
            from toolkits.mcp_toolkit.agent_mcp_toolkit import (
                get_all_tools as _get_mcp,
            )
            all_tools.extend(_get_mcp())
        except ImportError:
            # The MCP toolkit is optional - skip gracefully
            pass

    # -----------------------------------------------------------------------
    # 3e. The retrieval of the agent's own project
    # -----------------------------------------------------------------------
    # The adapter of the ``RAG`` package.  It is imported behind a guard, and
    # it hands over nothing unless TORVALDS_PROJECT_INDEX is set: the index is
    # the only part of the agent that needs a build, and an agent whose tools
    # include one that can only answer "there is no index" is worse than an
    # agent without it.
    if include_project_rag_tools:
        try:
            from toolkits.project_rag_toolkit.agent_project_rag_toolkit import (
                get_all_tools as _get_project_rag,
            )
            all_tools.extend(_get_project_rag())
        except ImportError:
            # The project RAG toolkit is optional - skip gracefully
            pass

    return all_tools


def build_tool_retriever(
    llm,
    similarity_top_k: int = 8,
    include_cache_tools: bool = True,
    include_math_tools: bool = True,
    include_git_tools: bool = True,
    include_os_tools: bool = True,
    include_linux_tools: bool = True,
    include_github_tools: bool = True,
    include_db_tools: bool = True,
    include_apt_tools: bool = True,
    include_windows_tools: bool = True,
    include_xlsx_tools: bool = True,
    include_data_analysis_tools: bool = True,
    include_project_manager_tools: bool = True,  # NEW: Step 05
    include_mikrotik_tools: bool = True,  # NEW: MikroTik RouterOS toolkit
    include_shodan_tools: bool = True,  # NEW: Shodan internet-exposure toolkit
    include_mcp_tools: bool = True,  # NEW: Model Context Protocol toolkit
    include_project_rag_tools: bool = True,  # the retrieval of the agent's own project
    tools: Optional[List[FunctionTool]] = None,
    on_retrieve: Optional[Callable[[List[FunctionTool]], None]] = None,
) -> tuple:
    """
    Build a tool retriever that loads tools on-demand based on query semantics.

    Args:
        llm: The LLM instance to use for embedding/retrieval.
        similarity_top_k: Number of top tools to retrieve per query.
        include_*_tools: Flags to enable/disable entire toolkit categories.
        tools: The tools to index.  ``None`` collects them from the
            toolkits - the default.  A caller that has already collected
            them hands the list over, so that the toolkits are not
            imported twice and the indexed tools are the very tools the
            caller knows about.
        on_retrieve: Called with the tools the retriever hands out.  The
            tools it hands out are the tools the agent holds for that
            question, and a caller that shows them needs to know them.

    Returns:
        tuple: (tool_retriever, all_tools_list)
    """
    all_tools = (
        list(tools)
        if tools is not None
        else collect_tools(
            include_cache_tools=include_cache_tools,
            include_math_tools=include_math_tools,
            include_git_tools=include_git_tools,
            include_os_tools=include_os_tools,
            include_linux_tools=include_linux_tools,
            include_github_tools=include_github_tools,
            include_db_tools=include_db_tools,
            include_apt_tools=include_apt_tools,
            include_windows_tools=include_windows_tools,
            include_xlsx_tools=include_xlsx_tools,
            include_data_analysis_tools=include_data_analysis_tools,
            include_project_manager_tools=include_project_manager_tools,
            include_mikrotik_tools=include_mikrotik_tools,
            include_shodan_tools=include_shodan_tools,
            include_mcp_tools=include_mcp_tools,
            include_project_rag_tools=include_project_rag_tools,
        )
    )

    # -----------------------------------------------------------------------
    # 4. Build ObjectIndex over tool objects for semantic retrieval
    # -----------------------------------------------------------------------
    # ObjectIndex properly wraps tools and returns FunctionTool instances
    tool_index = ObjectIndex.from_objects(
        all_tools,
        index_cls=VectorStoreIndex,
    )

    tool_retriever = tool_index.as_retriever(similarity_top_k=similarity_top_k)

    if on_retrieve is not None:
        # The retriever that writes down what it handed out.  The tools
        # it gives out are the tools the agent holds for that question.
        tool_retriever = RecordingObjectRetriever(
            retriever=tool_retriever.retriever,
            object_node_mapping=tool_retriever.object_node_mapping,
            node_postprocessors=tool_retriever.node_postprocessors,
            on_retrieve=on_retrieve,
        )

    return tool_retriever, all_tools


def create_agent_with_retriever(
    llm,
    memory,
    system_prompt: str,
    max_iterations: int = 50,
    similarity_top_k: int = 8,
    callback_manager: Optional[CallbackManager] = None,
    agent_class: type = FunctionAgent,
    tools: Optional[List[FunctionTool]] = None,
    indexed_tools: Optional[List[FunctionTool]] = None,
    on_retrieve: Optional[Callable[[List[FunctionTool]], None]] = None,
) -> FunctionAgent:
    """
    Create a FunctionAgent that uses on-demand tool retrieval.

    Args:
        llm: The LLM instance.
        memory: ChatMemoryBuffer instance.
        system_prompt: System prompt string.
        max_iterations: Max agent iterations per query.
        similarity_top_k: Tools retrieved per query.
        callback_manager: Optional callback manager to install on the LLM
                         instance for LLM-level event tracking (stats, HITL,
                         etc.). The manager passed to ``FunctionAgent`` is
                         silently dropped — FunctionAgent is a Pydantic model
                         with no ``callback_manager`` field — so it is bound to
                         the LLM here.

        agent_class: Agent class to instantiate.  Defaults to
                     ``FunctionAgent``; the HITL-aware orchestrator passes
                     ``components.hitl_agent.HITLFunctionAgent`` so the agent
                     can ask the human and wait for the answer.
        tools: The tools that are **always** there — the ones that are not
               retrieved, because the model has to be able to call them
               whatever the query is.  The skill tools are the ones: a
               skill is loaded on demand, and the model cannot ask for a
               skill it cannot see.  The retriever adds its own tools on
               top of these; the two lists are merged.
        indexed_tools: The tools the retriever indexes.  ``None``
               collects them from the toolkits - the default.  A caller
               that has already collected them hands the list over, so
               that the indexed tools are the very tools the caller
               knows about.
        on_retrieve: Called with the tools the retriever hands out for
               a question.  They are the tools the agent holds for that
               question.

    Returns:
        FunctionAgent configured with tool_retriever.
    """
    tool_retriever, _ = build_tool_retriever(
        llm,
        similarity_top_k=similarity_top_k,
        tools=indexed_tools,
        on_retrieve=on_retrieve,
    )

    agent = agent_class(
        llm=llm,
        tool_retriever=tool_retriever,
        tools=list(tools) if tools else [],
        memory=memory,
        system_prompt=system_prompt,
        max_iterations=max_iterations,
        # NOTE: FunctionAgent is a Pydantic model with no 'callback_manager'
        # field, so this argument is silently ignored. The callback manager
        # that actually receives LLM events is the one on the LLM instance —
        # it is bound per request by components.stats_handler.bind_callback_manager.
        callback_manager=callback_manager,
    )

    # Make sure the LLM carries the callback manager even if the agent was
    # created without one: llm_chat_callback resolves the manager from the
    # LLM instance, and an empty manager means no events are delivered.
    if callback_manager is not None:
        from components.stats_handler import bind_callback_manager

        bind_callback_manager(agent, callback_manager)

    return agent
