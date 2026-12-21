"""
The web commands of the console.

These are the ``\\routers``-style commands that the operator can type directly
in the REPL, next to ``\\projects`` and ``\\router-health``: a way to exercise
the path the model takes **without asking the model**.  That is the point of
them - a console command is a test of the plumbing, and it tells you whether
the search answers and what the browsing session holds, without a request to a
language model in between.

``\\web <query>``
    Search the web and print the pointers: rank, title, address, and the words
    around the match.

``\\web-status``
    What the web toolkit is configured to do, and what the session holds: the
    two switches, the three budgets, and how many pages are left.

They are thin wrappers around the same toolkit functions the agent uses, so
there is exactly one implementation of every operation.  The handler never
raises: a failure comes back as a readable message, and a toolkit that is not
installed produces a clear "not available" note instead of a traceback.

Category: Web
"""

from __future__ import annotations

import json
import logging
from typing import List, Tuple

logger = logging.getLogger(__name__)

__all__ = [
    "WEB_COMMANDS",
    "handle_web_command",
    "is_web_command",
]

#: The commands this module handles, mapped to their argument count.
#:
#: The value is the number of required arguments: ``0`` means the command takes
#: none, ``1`` means it takes the rest of the line - a query, which may contain
#: spaces, so the split is the command and then everything after it.
WEB_COMMANDS: dict = {
    "\\web": 1,
    "\\web-status": 0,
}


def _split(cmd: str) -> Tuple[str, List[str]]:
    """Split a command line into the command and its arguments.

    The argument is the **rest of the line** and not a word: a query is a
    sentence, and a console command that only took the first word of it would
    be a command nobody used twice.

    Args:
        cmd: The command line.

    Returns:
        The command, lowercased, and its argument as a one-element list - or
        an empty list when the command takes none.
    """
    text = cmd.strip()
    name, _, rest = text.partition(" ")
    name = name.lower()
    rest = rest.strip()
    if WEB_COMMANDS.get(name, 0) == 0 or not rest:
        return name, []
    return name, [rest]


def is_web_command(cmd: str) -> bool:
    """Check whether a command string is one of the web commands.

    Args:
        cmd: The command string to check.

    Returns:
        True when the command is handled by this module.
    """
    if not cmd:
        return False
    name = cmd.strip().split(" ", 1)[0].lower()
    return name in WEB_COMMANDS


def _render_search(envelope: dict, query: str) -> str:
    """Render the envelope of a search as the Markdown a console prints.

    Args:
        envelope: The envelope the tool answered.
        query: The question, for the heading.

    Returns:
        The Markdown.
    """
    if not envelope.get("ok"):
        return (
            f"# Web search\n\n"
            f"**The search did not answer:** {envelope.get('message', 'unknown')}\n\n"
            f"*({envelope.get('error', 'Error')})*\n"
        )

    lines = [f"# Web search - {query}", ""]
    results = envelope.get("results") or []
    providers = ", ".join(envelope.get("providers") or []) or "no engine"
    elapsed = envelope.get("elapsed_ms") or 0
    lines.append(f"**{len(results)}** result(s) from **{providers}** in {elapsed:.0f} ms")
    if envelope.get("duplicates_removed"):
        lines.append(f"{envelope['duplicates_removed']} duplicate(s) removed")
    if envelope.get("failed"):
        lines.append(f"engines that did not answer: {', '.join(envelope['failed'])}")
    lines.append("")

    if not results:
        lines.append("_No page matched. That is an answer, and not a failure._")
        return "\n".join(lines)

    for row in results:
        lines.append(f"{row['rank']}. **{row['title']}**")
        lines.append(f"   <{row['url']}>")
        if row.get("snippet"):
            lines.append(f"   {row['snippet']}")
        lines.append("")

    lines.append(f"_{envelope.get('notice', '')}_")
    return "\n".join(lines)


def _render_status() -> str:
    """Render the configuration and the state of the browsing session.

    Returns:
        The Markdown.
    """
    try:
        from toolkits.web_toolkit.tools import current_web_tools, get_web_tools_settings
    except ImportError:
        return "# Web\n\n**The web toolkit is not installed.**\n"

    settings = get_web_tools_settings()
    lines = ["# Web", ""]

    if settings.search_enabled:
        providers = ", ".join(settings.search.providers or ()) or "the module's list"
        lines.append(
            f"**Search:** on - {providers}, "
            f"{settings.search_default_limit} result(s) by default"
        )
    else:
        lines.append("**Search:** off (`web_search.enabled = false`)")

    if settings.browse_enabled:
        lines.append(
            f"**Browser:** on - {settings.max_chars} characters a page, "
            f"{settings.max_targets} targets, {settings.max_pages} pages a session, "
            f"depth {settings.max_depth}, timeout {settings.timeout:g} s"
        )
        lines.append(
            f"**Following a link off the host:** "
            f"{'paused, name it by its URL' if settings.follow_same_origin else 'allowed by number'}"
        )
    else:
        lines.append("**Browser:** off (`web_browser.enabled = false`)")

    lines.append("")

    if not settings.enabled:
        lines.append("_Both halves are off: the agent holds no web tool._")
        return "\n".join(lines)

    try:
        tools = current_web_tools()
    except Exception as failure:  # pragma: no cover - a broken installation
        lines.append(f"_The session could not be built: {failure}_")
        return "\n".join(lines)

    session = tools._session
    if session is None:
        lines.append(
            "_No session is open: the first `web_open_page` starts one with "
            f"{settings.max_pages} page(s)._"
        )
        return "\n".join(lines)

    summary = session.summary()
    lines.append(
        f"**Session:** {summary['pages_read']} of {settings.max_pages} page(s) read, "
        f"{summary['pages_left']} left"
    )
    view = session.current_view
    if view is not None:
        lines.append(f"**Open:** {view.title or '(no title)'} - <{view.url}>")
        lines.append(f"**Depth of this page:** {session.depth}")
    else:
        lines.append("**Open:** nothing")
    return "\n".join(lines)


async def handle_web_command(cmd: str) -> str:
    """Handle one web command of the console.

    The handler never raises: a failure is a sentence the operator can read,
    because a console command that dies with a traceback is a console command
    the operator stops typing.

    Args:
        cmd: The command line, e.g. ``"\\\\web python 3.13"``.

    Returns:
        The Markdown to print.
    """
    name, args = _split(cmd)

    if name == "\\web-status":
        try:
            return _render_status()
        except Exception as failure:  # pragma: no cover - defensive
            logger.debug("the web status failed", exc_info=True)
            return f"# Web\n\n**The status could not be read:** {failure}\n"

    if name != "\\web":
        return f"# Web\n\n**Unknown web command:** {name}\n"

    query = args[0] if args else ""
    if not query:
        return "# Web\n\n**Usage:** `\\web <query>`\n"

    try:
        from toolkits.web_toolkit.tools import web_search
    except ImportError:
        return "# Web search\n\n**The web toolkit is not installed.**\n"

    try:
        envelope = json.loads(web_search(query, limit=5))
    except Exception as failure:  # pragma: no cover - the toolkit handles its own
        logger.debug("the web search failed", exc_info=True)
        return f"# Web search\n\n**The search failed:** {failure}\n"

    return _render_search(envelope, query)
