"""The commands of the module, for the operator and for CI.

This is phase A, so two commands run: ``build --dry-run`` — what a real build
would spend, having written nothing — and ``status``.  ``build`` without
``--dry-run``, ``search`` and ``selftest`` arrive with the store and the
embedders in phase B, and they say so instead of pretending.

The output is for a human: the counts, the table of the skips with the reason
of each, and — when ``-v`` is given — the files themselves.  Nothing here is a
number a caller has to parse, because the caller is meant to import the
package, not to read a terminal.  No path of the machine is printed: the
project is named, and the index is named as the settings name it, relative to
the project.

Exit codes: ``0`` success, ``1`` the index is missing or stale when the
command needed it fresh, ``2`` the module could not do the work, with the
typed error printed as one line.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

from .chunker import chunk_file
from .corpus import CorpusScan, Skip, scan_corpus
from .errors import CorpusError, ProjectRagError
from .manifest import Format, IndexPlan, Manifest
from .settings import Settings


def main(argv: list[str] | None = None) -> int:
    """Run one command of the module.

    Args:
        argv: The arguments, without the name of the program.

    Returns:
        The exit code: ``0`` success, ``1`` a stale or missing index, ``2`` a
        failure the module knows how to name.
    """
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2

    try:
        return args.handler(args)
    except ProjectRagError as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    """Return the parser of the commands of the module.

    Returns:
        The parser, with ``build`` and ``status`` wired to their handlers.
    """
    parser = argparse.ArgumentParser(
        prog="python -m RAG",
        description="Index a project's code and documentation, and search it.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="print every skipped path")
    commands = parser.add_subparsers(dest="command")

    build = commands.add_parser("build", help="build the index, or say what it would cost")
    build.add_argument("--root", default=None, help="the project to index (default: .)")
    build.add_argument(
        "--dry-run",
        action="store_true",
        help="read the corpus and report the cost; write nothing and embed nothing",
    )
    build.add_argument(
        "--chunk-chars", type=int, default=None, help="the size of one chunk, in characters"
    )
    build.add_argument(
        "--overlap-chars", type=int, default=None, help="how much of a chunk is repeated"
    )
    build.set_defaults(handler=_build)

    status = commands.add_parser("status", help="what the index holds, and how it differs")
    status.add_argument("--root", default=None, help="the project to inspect (default: .)")
    status.set_defaults(handler=_status)

    return parser


def _settings_of(args: argparse.Namespace) -> Settings:
    """Return the settings of one command: the environment, then the flags.

    Args:
        args: The parsed arguments.

    Returns:
        The settings, with the flags of the command applied on top.
    """
    settings = Settings.from_env(root=Path(args.root) if args.root else None)
    overrides = {
        name: getattr(args, name)
        for name in ("chunk_chars", "overlap_chars")
        if getattr(args, name, None) is not None
    }
    return replace(settings, **overrides) if overrides else settings


def _work(settings: Settings) -> tuple[CorpusScan, IndexPlan, Manifest | None, float]:
    """Read the corpus, chunk it, and work out what a build would do.

    Nothing is embedded and nothing is written — the work of both commands is
    the same up to the first embedding call.

    Args:
        settings: The settings of the command.

    Returns:
        The corpus, the plan, the manifest of the index that exists (or
        ``None``), and the seconds the work took.

    Raises:
        CorpusError: The corpus cannot be read, or would make more chunks than
            ``Settings.max_chunks`` allows.  The cap is a refusal of the build
            rather than a failure of the corpus; it is raised here because it
            belongs to the command the operator asked for, and the
            ``ProjectIndex`` of phase B enforces it as well.
    """
    started = time.perf_counter()
    scan = scan_corpus(settings)
    chunks = {one.path: chunk_file(one.path, one.text, settings) for one in scan.files}

    manifest_path = settings.index_path / Format.NAME
    existing = Manifest.load(manifest_path) if manifest_path.is_file() else None
    baseline = existing or Manifest.empty(
        embedder=settings.embedder_name,
        chunk_chars=settings.chunk_chars,
        overlap_chars=settings.overlap_chars,
    )

    plan = baseline.plan(
        scan,
        chunks,
        embedder=settings.embedder_name,
        chunk_chars=settings.chunk_chars,
        overlap_chars=settings.overlap_chars,
    )

    if settings.max_chunks and plan.chunks > settings.max_chunks:
        raise CorpusError(
            f"the corpus would make {plan.chunks:,} chunks, over the cap of "
            f"{settings.max_chunks:,}",
            "raise TORVALDS_RAG_MAX_CHUNKS, or exclude more of the project",
        )

    return scan, plan, existing, time.perf_counter() - started


def _build(args: argparse.Namespace) -> int:
    """Run ``build``: the plan and the cost, or a refusal to write anything yet.

    Args:
        args: The parsed arguments.

    Returns:
        The exit code.
    """
    settings = _settings_of(args)
    scan, plan, _, elapsed = _work(settings)
    _print_corpus(scan, settings, plan)
    _print_skips(scan, verbose=args.verbose)

    if not args.dry_run:
        for line in (
            "",
            "build        the store and the embedders are phase B of",
            "             docs/proposals/rag-module.md; nothing was embedded",
            "hint         run the same command with --dry-run to see what it would cost",
        ):
            print(line, file=sys.stderr)
        return 2

    print(f"dry run      nothing was written ({elapsed:.2f}s of reading and chunking)")
    return 0


def _status(args: argparse.Namespace) -> int:
    """Run ``status``: what the index holds, and what the project looks like now.

    Args:
        args: The parsed arguments.

    Returns:
        The exit code: ``1`` when there is no index, or the index does not
        match the project that is on disk now.
    """
    settings = _settings_of(args)
    scan, plan, previous, _ = _work(settings)
    _print_corpus(scan, settings, plan)
    _print_skips(scan, verbose=args.verbose)

    shown = Path(settings.index_dir).as_posix()
    print()
    if previous is None:
        print(f"index        no index at {shown}")
        print("hint         python -m RAG build")
        return 1

    print(f"index        {shown}: {previous.file_count:,} files, {previous.chunk_count:,} chunks")
    print(f"embedder     {previous.embedder}")
    print(
        f"chunks       {previous.chunk_chars:,} characters with "
        f"{previous.overlap_chars:,} of overlap"
    )
    print(
        f"changes      {len(plan.added)} added, {len(plan.changed)} changed, "
        f"{len(plan.removed)} removed, {len(plan.unchanged)} unchanged"
    )
    print(f"next build   would embed {plan.embedded:,} chunks and reuse {plan.reused:,}")
    return 0 if plan.is_noop else 1


def _print_corpus(scan: CorpusScan, settings: Settings, plan: IndexPlan) -> None:
    """Print the size of the corpus and the size of the index it would make.

    The project is named and not pathed: the name of a directory is what a
    report needs, and a path of the machine never leaves the machine
    (rule 7 of ``DEVELOPMENT_RULES.md``).

    Args:
        scan: The corpus.
        settings: The settings of the command.
        plan: What a build would do.
    """
    name = Path(settings.root).expanduser().resolve().name or "the project"
    print(f"project      {name}: {scan.file_count:,} files, {scan.size_bytes:,} bytes")
    print(f"corpus       {scan.chars:,} characters, ~{scan.tokens:,} tokens (4 characters each)")
    print(
        f"chunks       {plan.chunks:,} at {settings.chunk_chars:,} characters with "
        f"{settings.overlap_chars:,} of overlap"
    )
    print(f"embedding    {plan.embedded:,} calls, {plan.reused:,} chunks reused")


def _print_skips(scan: CorpusScan, *, verbose: bool) -> None:
    """Print the table of the skips, and the files themselves when asked.

    The reasons that did not happen are printed with a zero: the table is the
    whole policy, and the operator must be able to see what it does not do.

    Args:
        scan: The corpus.
        verbose: Whether to list every skipped path under its reason.
    """
    counts = scan.skipped_counts
    table = "  ".join(f"{reason} {counts[reason]:,}" for reason in Skip.ORDER)
    print(f"skipped      {table}")
    if not verbose:
        return
    for entry in scan.skipped:
        print(f"  {entry.reason:<12} {entry.path}  ({entry.detail})")
