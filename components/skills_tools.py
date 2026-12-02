"""
Skills — the agent-facing half: the two tools that load a skill.

Why this module exists
----------------------
``components/skills.py`` knows what a skill is and how it is found.  This
module turns that into the three tools the model calls:

* ``list_skills`` — the catalog, fetched **on demand**;
* ``activate_skill`` — the body of one skill, cut to a token limit;
* ``install_skill`` — the copy of a skill into the local skills folder of
  the project, which is where the procedures of a project live.

The point of the split is the *cost*.  A catalog that sits in the system
prompt is paid on every request and grows with every skill; the
measurement in ``investigate/agent-skills/`` puts a catalog of twenty
skills at 908 tokens — 16.5% of the prompt budget of the operator's model.
Here the catalog is a tool *result*: it costs the runs that ask for it, and
it lands in the conversation, where the context guard drops it once it
grows old.

When there is no skill at all, this module returns **no tools at all**, so
the feature costs nothing on a machine that does not use it.

Category: Infrastructure
Retriever Keywords: skills, skill, activate_skill, list_skills, tools
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from llama_index.core.tools import FunctionTool
from pydantic import Field, create_model

from components.skills import (
    DEFAULT_BODY_TOKEN_LIMIT,
    DEFAULT_CATALOG_LIMIT,
    Skill,
    agent_skills_root,
    cap_body,
    default_skill_roots,
    discover_skills,
    find_skill,
    find_skill_in_roots,
    project_skills_root,
    render_catalog,
    render_prompt_section,
    skill_roots,
)
from components.skills import install_skill as install_skill_into_project
from components.tokens import get_tokenizer

logger = logging.getLogger(__name__)

#: The description of ``list_skills``.
LIST_SKILLS_DESCRIPTION = (
    "List the skills of this machine: the name of each and what it is for. "
    "A skill is a procedure for a task that needs one. Call this before "
    "such a task."
)

#: The description of ``activate_skill``.
ACTIVATE_SKILL_DESCRIPTION = (
    "Load the instructions of a named skill - the name must be one that "
    "list_skills returned. Follow them for the task at hand."
)

#: The description of ``install_skill``.
INSTALL_SKILL_DESCRIPTION = (
    "Copy a skill into the project: the procedure is written into the "
    "`.torvalds/skills` folder of the project, where it wins over the one "
    "it was copied from. Use it when the user asks to add a skill to the "
    "project."
)

#: The schema of ``list_skills`` — it takes nothing.
LIST_SKILLS_SCHEMA = create_model("ListSkillsArgs")

#: The schema of ``activate_skill``.
#:
#: The name is a **free string**, not an enum of the names of the skills:
#: an enum grows with every skill the operator writes, and it is paid on
#: every request.  The names are fetched by ``list_skills`` instead.
ACTIVATE_SKILL_SCHEMA = create_model(
    "ActivateSkillArgs",
    name=(
        str,
        Field(description="The name of the skill to load, as list_skills gave it."),
    ),
)

#: The schema of ``install_skill``.
INSTALL_SKILL_SCHEMA = create_model(
    "InstallSkillArgs",
    name=(
        str,
        Field(
            description=(
                "The name of the skill to copy into the project, as "
                "list_skills gave it."
            )
        ),
    ),
    overwrite=(
        bool,
        Field(
            default=False,
            description=(
                "Replace a skill of the same name that is already in the "
                "project. Off by default."
            ),
        ),
    ),
)


def source_of(skill: Skill, project_root: Optional[Path] = None) -> str:
    """Return where a skill came from, in a form the operator may read.

    The path of a file of the machine of the operator is private: the
    home, the account, the working copy.  A skill that is loaded shows
    where it came from, and that line is in the conversation the operator
    reads — so it is written the way a documentation writes a path: the
    path of the project, or ``~`` for the home.

    Args:
        skill: The skill.
        project_root: The path of the project the agent works in.

    Returns:
        The path of the skill, relative to the project when it is inside
        it, and under ``~`` when it is inside the home.
    """
    path = skill.path

    if project_root is not None:
        try:
            relative = path.relative_to(project_root)
        except ValueError:
            pass
        else:
            return str(relative) or path.name

    # The assets of the agent: the path is written from the root of the
    # agent, so that the folder the agent is installed in — a path of
    # the machine — never leaves the machine.
    agent_root = agent_skills_root().parent.parent
    try:
        relative = path.relative_to(agent_root)
    except ValueError:
        pass
    else:
        return str(relative) or path.name

    home = Path(os.path.expanduser("~"))
    try:
        relative = path.relative_to(home)
    except ValueError:
        return str(path)

    return f"~/{relative}"


def get_skill_tools(
    roots: Optional[Sequence[Path]] = None,
    skills: Optional[Sequence[Skill]] = None,
    body_token_limit: int = DEFAULT_BODY_TOKEN_LIMIT,
    catalog_limit: int = DEFAULT_CATALOG_LIMIT,
    tokenizer: Optional[Callable[[str], Sequence[Any]]] = None,
    project_root: Optional[Path] = None,
) -> List[FunctionTool]:
    """Return the tools that load the skills — or none at all.

    There is no point in giving the model a tool that has nothing to
    return, so a machine without skills gets no tools: the feature costs
    nothing when it is not used.

    Args:
        roots: The roots the skills are looked for in.  Defaults to the
            skills of the operator and the skills of the project.  The
            roots are read again when a skill is installed, so that the
            copy is in the catalog right away.
        skills: The skills themselves, when they were already discovered.
        body_token_limit: How many tokens the body of a skill may take
            when it is loaded.
        catalog_limit: How many skills the catalog may name at once.
        tokenizer: The tokenizer the body is measured with.  Without one,
            four characters per token are assumed.
        project_root: The path of the project the agent works in.  The
            ``install_skill`` tool needs it, and it is not added when
            there is no project to install a skill into.

    Returns:
        The tools — ``[]`` when there is no skill.
    """
    if skills is None:
        if roots is None:
            roots = default_skill_roots()
        skills = discover_skills(roots)

    if not skills:
        logger.debug("No skills — the skill tools are not added.")
        return []

    logger.info(
        "Skills: %d found — the catalog is loaded on demand, not in the prompt.",
        len(skills),
    )

    if tokenizer is None:
        # A tokenizer that cannot be loaded is not a reason to lose the
        # feature: the body of a skill is then measured with the estimate
        # of the agent — four characters per token.
        tokenizer = get_tokenizer()

    # The skills are held in a holder, and not in a closure variable:
    # an installed skill is discovered again, and the catalog names it
    # right away — without waiting for the next start.
    holder: Dict[str, Any] = {"skills": list(skills)}

    # The local folder of the project: the copy of a skill is written
    # into it, and the source of the copy is looked for outside of it.
    project_skills_dir = (
        project_skills_root(project_root)
        if project_root is not None
        else None
    )

    def list_skills() -> str:
        """Return the catalog of the skills."""
        return render_catalog(holder["skills"], limit=catalog_limit)

    def activate_skill(name: str) -> str:
        """Return the instructions of the skill called *name*."""
        skill = find_skill(holder["skills"], name)
        if skill is None:
            known = ", ".join(item.name for item in holder["skills"])
            return f"There is no skill called '{name}'. The skills are: {known}."

        body = cap_body(skill.body, limit=body_token_limit, tokenizer=tokenizer)
        source = source_of(skill, project_root)
        return f"Skill: {skill.name}\nSource: {source}\n\n{body}"

    def install_skill(name: str, overwrite: bool = False) -> str:
        """Copy the skill called *name* into the project."""
        # The source of the copy is looked for **outside** the project:
        # the copy that is already in the project wins over the one it
        # was copied from, and the copy of a copy is no copy at all.
        source = None
        if roots is not None:
            source = find_skill_in_roots(
                roots,
                name,
                exclude=project_skills_dir,
            )

        if source is None:
            if find_skill(holder["skills"], name) is None:
                known = ", ".join(item.name for item in holder["skills"])
                return (
                    f"There is no skill called '{name}'. "
                    f"The skills are: {known}."
                )
            return (
                f"The skill '{name}' is already in the project, and there is "
                f"no other copy of it to copy from."
            )

        result = install_skill_into_project(
            source,
            project_root=project_root,
            overwrite=overwrite,
        )

        if result.installed and roots is not None:
            # The discovery is run again: the copy is in the catalog, and
            # the model can load it in this very run.
            holder["skills"] = discover_skills(roots)

        return result.message

    tools = [
        FunctionTool.from_defaults(
            fn=list_skills,
            name="list_skills",
            description=LIST_SKILLS_DESCRIPTION,
            fn_schema=LIST_SKILLS_SCHEMA,
        ),
        FunctionTool.from_defaults(
            fn=activate_skill,
            name="activate_skill",
            description=ACTIVATE_SKILL_DESCRIPTION,
            fn_schema=ACTIVATE_SKILL_SCHEMA,
        ),
    ]

    if project_root is not None:
        # The copy of a skill is only worth a tool when there is a
        # project to copy it into.
        tools.append(
            FunctionTool.from_defaults(
                fn=install_skill,
                name="install_skill",
                description=INSTALL_SKILL_DESCRIPTION,
                fn_schema=INSTALL_SKILL_SCHEMA,
            )
        )

    return tools


def build_skills(
    enabled: bool = True,
    dirs: str = "",
    catalog_in_prompt: bool = False,
    body_token_limit: int = DEFAULT_BODY_TOKEN_LIMIT,
    project_root: Optional[Path] = None,
) -> Tuple[List[FunctionTool], str, List[Skill]]:
    """Return the tools, the text for the prompt, and the skills.

    This is the one call the orchestrators make.  Everything the feature
    needs is in the result, and everything the feature is *not* allowed to
    cost is left out: with no skills there are no tools and no text.

    Args:
        enabled: Whether the feature is on at all.
        dirs: Extra roots the skills are looked for in, separated by the
            separator of the platform.  They are **added** to the roots of
            the operator and to the skills of the project, and they lose
            against the skills of the project.
        catalog_in_prompt: Whether the catalog is listed in the prompt.
            Off by default — the catalog is the expensive part.
        body_token_limit: How many tokens the body of a skill may take
            when it is loaded.
        project_root: The path of the project the agent works in.  Its
            ``.torvalds/skills`` folder is looked for at start-up, and
            its skills win over the ones of the operator with the same
            name — the rule holds for a third-party repository as well.
            Defaults to the directory the agent runs in.

    Returns:
        The triple ``(tools, prompt_section, skills)``.  The prompt
        section is the empty string when there is no skill.
    """
    if not enabled:
        return [], "", []

    # The roots carry the priority: the skills of the operator, then the
    # packs that come from elsewhere, and the skills of the project last —
    # the project wins, and it is looked for whatever the setting says.
    roots = skill_roots(project_root=project_root, dirs=dirs)
    skills = discover_skills(roots)
    if not skills:
        return [], "", []

    tools = get_skill_tools(
        roots=roots,
        skills=skills,
        body_token_limit=body_token_limit,
        project_root=project_root,
    )
    section = render_prompt_section(skills, catalog_in_prompt=catalog_in_prompt)

    return tools, section, skills
