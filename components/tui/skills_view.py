"""
The skills the agent carries, and the root each one was read from.

This is the **view** of a command and not a tool of the model: it reads the
roots the agent reads at start-up and it renders them for the operator.

The discovery is **repeated on every invocation**, and it is not taken from
the snapshot of the start-up: a skill copied into the folder of the project
during a session is shown by the command that follows the copy, and the
operator is not told to restart the agent to see it.

The roots are the priority list of :func:`components.skills.skill_roots`,
read in its order, and the order **is** the rule: a skill of a later root
replaces the one of an earlier root that carries the same name.  The pane
therefore says which copy wins.  A bundled skill and a copy of it in the
project are one procedure to the model and two different files to the
operator, and a list that shows the name twice without saying which one is
loaded is a list that answers nothing.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from components.config import config
from components.skills import (
    Skill,
    default_skill_roots,
    discover_skills,
    root_scope,
    skill_roots,
)

#: The title of the pane, and the mark of the feature in the document.
TITLE = "# 📜 Skills"

#: The label of the roots that are not the two of the project.
_SCOPE_LABELS: Dict[str, str] = {
    "agent": "Bundled with the agent",
    "user": "Skills of the operator",
}

#: The label of a root that belongs to the project but is not one of its two.
_EXTRA_LABEL = "Extra root"


@dataclass(frozen=True)
class SkillGroup:
    """
    The skills one root carries.

    Attributes:
        label: Where the root stands in the priority list, in words.
        path: The root itself.
        scope: ``"agent"``, ``"user"`` or ``"project"`` — the value of
            :func:`components.skills.root_scope`.
        skills: The skills found in it, sorted by name.
    """

    label: str
    path: Path
    scope: str
    skills: Tuple[Skill, ...]


# ---------------------------------------------------------------------------
# Where the skills are read from
# ---------------------------------------------------------------------------


def _project_of(project_root: Optional[Path]) -> Path:
    """Return the project the group labels are computed against."""
    return Path(project_root) if project_root is not None else Path.cwd()


def group_label(root: Path, project_root: Optional[Path] = None) -> str:
    """
    Return the label of a root: where its skills came from.

    The two roots of the project are told apart — ``.torvalds/skills`` holds
    the procedures the operator installed for this project, and ``skills/``
    is the folder a third-party repository carries — because the first one
    is the one the operator copies into.

    Args:
        root: The root.
        project_root: The path of the project.  Defaults to the directory
            the agent runs in.

    Returns:
        The label, in the words of the priority list.
    """
    root = Path(root)
    scope = root_scope(root)
    if scope in _SCOPE_LABELS:
        return _SCOPE_LABELS[scope]

    project = _project_of(project_root)
    _, _, project_own, project_local = default_skill_roots(project)
    if root == project_local:
        return "This project"
    if root == project_own:
        return "The project's `skills` folder"
    return _EXTRA_LABEL


def collect_skill_groups(
    settings: Any = None,
    project_root: Optional[Path] = None,
) -> List[SkillGroup]:
    """
    Return the skills of every root, grouped by the root they came from.

    A root that does not exist, or that holds no skill, is left out: an
    empty table row is noise, and the operator reads the list to find out
    what the agent can do and not which folders the agent looked in.

    Args:
        settings: The configuration of the agent.  ``None`` means the
            configuration of the running agent.
        project_root: The path of the project.  Defaults to the directory
            the agent runs in.

    Returns:
        The groups, in the order the roots are read — which is the priority.
    """
    source = config if settings is None else settings
    if not source.get("skills.enabled"):
        return []

    groups: List[SkillGroup] = []
    for root in skill_roots(project_root, source.get("skills.dirs") or ""):
        found = discover_skills([root])
        if not found:
            continue
        groups.append(
            SkillGroup(
                label=group_label(root, project_root),
                path=Path(root),
                scope=root_scope(root),
                skills=tuple(found),
            )
        )
    return groups


def winners(groups: Sequence[SkillGroup]) -> Dict[str, int]:
    """
    Return the index of the group whose copy of each name is loaded.

    The roots are read in the order of their priority and a later root
    replaces an earlier one, so the **last** group that carries a name is
    the one that wins.

    Args:
        groups: The groups, in the order the roots are read.

    Returns:
        A mapping of the skill name to the index of its group.
    """
    won: Dict[str, int] = {}
    for index, group in enumerate(groups):
        for skill in group.skills:
            won[skill.name] = index
    return won


# ---------------------------------------------------------------------------
# The pane
# ---------------------------------------------------------------------------


def display_path(path: Path, project_root: Optional[Path] = None) -> str:
    """
    Return a root as the operator reads it: relative, or under the home.

    A path of the machine is **displayed** and never published — the pane of
    a command is read by the operator on the machine the agent runs on.  The
    project comes first because it is the shorter form of the two, and the
    home is written the way a documentation writes it.

    Args:
        path: The path to write.
        project_root: The path of the project.  Defaults to the directory
            the agent runs in.

    Returns:
        The path, relative to the project or to the home, and unchanged when
        it is under neither.
    """
    path = Path(path)
    try:
        return str(path.relative_to(_project_of(project_root)))
    except ValueError:
        pass

    home = Path.home()
    try:
        return "~/" + str(path.relative_to(home))
    except ValueError:
        return str(path)


def render_skills_markdown(
    groups: Sequence[SkillGroup],
    enabled: bool = True,
    project_root: Optional[Path] = None,
) -> str:
    """
    Render the skills as the document pane shows them.

    Args:
        groups: The groups, in the order the roots are read.
        enabled: Whether the feature is on at all.  The pane says so when it
            is not, because an empty list and a switched-off feature are two
            different answers.
        project_root: The path of the project, for the short form of a root.

    Returns:
        The markdown of the pane.
    """
    if not enabled:
        return (
            f"{TITLE}\n\n"
            "The skills are switched off: `skills.enabled` is `false` in the "
            "configuration, so the agent loads none of them and the catalog "
            "is not in the prompt.\n\n"
            "Switch the feature on with `\\config skills.enabled true`, and "
            "restart the agent: the tools of the skills are built at "
            "start-up.\n"
        )

    if not groups:
        return (
            f"{TITLE}\n\n"
            "There are no skills on this machine.\n\n"
            "A skill is a folder that carries a `SKILL.md`, in one of the "
            "roots the agent reads: `assets/skills` of the agent, "
            "`~/.config/torvalds/skills`, or `.torvalds/skills` of the "
            "project.\n"
        )

    won = winners(groups)
    total = len(won)

    lines = [
        TITLE,
        "",
        f"**{total} in effect, read from {len(groups)} "
        f"{'root' if len(groups) == 1 else 'roots'}, in the order of their "
        "priority.**",
        "",
        "| Root | Where | Skills | Loaded |",
        "| :--- | :--- | ---: | ---: |",
    ]

    for index, group in enumerate(groups):
        loaded = sum(1 for skill in group.skills if won[skill.name] == index)
        lines.append(
            f"| {group.label} | `{display_path(group.path, project_root)}` | "
            f"{len(group.skills)} | {loaded} |"
        )

    for index, group in enumerate(groups):
        lines += [
            "",
            f"## {group.label} — `{display_path(group.path, project_root)}`",
            "",
        ]
        for skill in group.skills:
            line = f"- **{skill.name}** — {skill.summary}"
            if won[skill.name] != index:
                winner = groups[won[skill.name]].label
                line += f"  *(overridden by {winner})*"
            lines.append(line)

    lines += [
        "",
        "---",
        "",
        "A bundled skill is read **in place**: it is already loaded, and "
        "copying it changes nothing. Copy one into `.torvalds/skills/` to "
        "**pin** it to this project, or to **override** it with a local "
        "version — the last root that carries a name is the one the agent "
        "reads.",
        "",
    ]
    return "\n".join(lines)
