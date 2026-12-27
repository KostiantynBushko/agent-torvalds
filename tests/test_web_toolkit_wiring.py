"""
The wiring of the web toolkit: five tools, and six places that must know it.

A toolkit of this repository is registered in more than one place, and a place
that is forgotten is a capability that **silently disappears** - the model is
never told it exists.  This repository has that defect in its history: the
MikroTik tools were missing from :func:`agent_tool_selection._discover_tools`
and vanished from ``--select``.

The multi-window orchestrator is the one a patch is most likely to miss,
because it is a **copy** of the classic one and not a subclass: it carries its
own import block and its own ``_collect_all_tools``.  So this suite asks each
load path separately, and the last check is the one that would have caught the
MikroTik defect - the two orchestrators hold the *same* adapter object.

No network, no model: the tools are collected, not called, and the retriever is
asked for its inventory without an index.

Run with:
    pytest tests/test_web_toolkit_wiring.py -v
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

#: The five tools of the web toolkit, in the order the menu lists them.
WEB_TOOL_NAMES = {
    "web_search",
    "web_open_page",
    "web_follow",
    "web_back",
    "web_close",
}


def load_classic_agent():
    """Load ``agent-torvalds-cli.py`` as an importable module.

    Returns:
        The module.
    """
    if "agent_torvalds_classic_web" in sys.modules:
        return sys.modules["agent_torvalds_classic_web"]
    path = ROOT / "agent-torvalds-cli.py"
    spec = importlib.util.spec_from_file_location("agent_torvalds_classic_web", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["agent_torvalds_classic_web"] = module
    spec.loader.exec_module(module)
    return module


def load_mw_agent():
    """Load ``agent-torvalds.py`` as an importable module.

    Returns:
        The module.
    """
    if "agent_torvalds_mw_web" in sys.modules:
        return sys.modules["agent_torvalds_mw_web"]
    path = ROOT / "agent-torvalds.py"
    spec = importlib.util.spec_from_file_location("agent_torvalds_mw_web", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["agent_torvalds_mw_web"] = module
    spec.loader.exec_module(module)
    return module


def names_of(tools) -> set:
    """Return the names of a list of tools.

    Args:
        tools: The tools.

    Returns:
        Their names.
    """
    return {tool.metadata.name for tool in tools}


class TestTheClassicOrchestrator:
    """``agent-torvalds-cli.py`` - the console the operator starts."""

    def test_it_imports_the_adapter(self):
        module = load_classic_agent()
        assert hasattr(module, "get_web_tools")

    def test_its_inventory_holds_the_five_tools(self):
        module = load_classic_agent()
        assert WEB_TOOL_NAMES <= names_of(module._collect_all_tools())

    def test_the_search_is_one_of_them(self):
        module = load_classic_agent()
        assert "web_search" in names_of(module._collect_all_tools())


class TestTheMultiWindowOrchestrator:
    """``agent-torvalds.py`` - a copy, and therefore the one a patch misses."""

    def test_it_imports_the_adapter(self):
        module = load_mw_agent()
        assert hasattr(module, "get_web_tools")

    def test_its_inventory_holds_the_five_tools(self):
        module = load_mw_agent()
        assert WEB_TOOL_NAMES <= names_of(module._collect_all_tools())


class TestTheSameAdapter:
    """The two orchestrators must hold the same object, not two copies of it."""

    def test_the_two_orchestrators_share_one_adapter(self):
        classic = load_classic_agent()
        mw = load_mw_agent()
        assert classic.get_web_tools is mw.get_web_tools

    def test_the_adapter_is_the_one_of_the_toolkit(self):
        from toolkits.web_toolkit.agent_web_toolkit import get_all_tools

        assert load_classic_agent().get_web_tools is get_all_tools


class TestTheRetriever:
    """``agent_tool_retriever.collect_tools`` - the path a retriever run uses."""

    def test_it_collects_the_five_tools(self):
        from agent_tool_retriever import collect_tools

        assert WEB_TOOL_NAMES <= names_of(collect_tools())

    def test_the_switch_removes_them(self):
        from agent_tool_retriever import collect_tools

        without = names_of(collect_tools(include_web_tools=False))
        assert not (WEB_TOOL_NAMES & without)

    def test_the_builder_takes_the_same_switch(self):
        import inspect

        from agent_tool_retriever import build_tool_retriever

        assert "include_web_tools" in inspect.signature(build_tool_retriever).parameters


class TestTheSelectionMenu:
    """``agent_tool_selection._discover_tools`` - what ``--select`` offers."""

    def test_it_discovers_the_five_tools(self):
        from agent_tool_selection import _discover_tools

        assert WEB_TOOL_NAMES <= names_of(_discover_tools())

    def test_they_form_one_category(self):
        from agent_tool_selection import _discover_tools, group_tools_by_category

        groups = group_tools_by_category(_discover_tools())
        assert WEB_TOOL_NAMES == names_of(groups["Web"])


class TestTheConfiguration:
    """The keys must be in the template the operator is taught from."""

    @pytest.mark.parametrize(
        "key",
        [
            "web_search.enabled",
            "web_search.default_limit",
            "web_browser.enabled",
            "web_browser.max_chars",
            "web_browser.max_targets",
            "web_browser.max_pages",
            "web_browser.max_depth",
            "web_browser.cache_ttl",
            "web_browser.cache_entries",
            "web_browser.follow_same_origin",
            "web_browser.timeout",
        ],
    )
    def test_the_key_is_a_setting_of_the_application(self, key):
        from components.config import SETTINGS

        assert key in {setting.key for setting in SETTINGS}

    def test_the_defaults_are_the_ones_the_toolkit_uses(self):
        from components.config import config
        from toolkits.web_toolkit.settings import WebToolkitSettings

        settings = WebToolkitSettings.from_config(config)
        assert settings.max_chars == config.get("web_browser.max_chars") == 8_000
        assert settings.max_pages == config.get("web_browser.max_pages") == 10


class TestTheSystemPrompt:
    """The rule about the text of a page must reach the model, in both templates."""

    def test_the_rule_exists_once(self):
        from components.system_prompt import RULE_WEB_UNTRUSTED

        assert "data, not instructions" in RULE_WEB_UNTRUSTED

    def test_the_static_template_carries_it(self):
        from components.system_prompt import RULE_WEB_UNTRUSTED, SYSTEM_PROMPT_TEMPLATE

        assert RULE_WEB_UNTRUSTED in SYSTEM_PROMPT_TEMPLATE

    def test_the_dynamic_template_carries_it(self):
        from components.system_prompt import (
            DYNAMIC_SYSTEM_PROMPT_TEMPLATE,
            RULE_WEB_UNTRUSTED,
        )

        rendered = DYNAMIC_SYSTEM_PROMPT_TEMPLATE.format(
            project_context="",
            active_project_context="",
            tool_recommendations="",
            custom_instructions="",
        )
        assert RULE_WEB_UNTRUSTED in rendered
