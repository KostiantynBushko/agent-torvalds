"""The commands of the module, for the operator and for CI.

Four commands run: ``build`` — the index, or with ``--dry-run`` what it would
cost, having written nothing — ``search``, ``status`` and ``selftest``.  The
output is for a human: the counts, the table of the skips with the reason of
each, and, for a search, ``path:lines`` with a score and the first 200
characters of the chunk.  The command exists to show whether the right file comes
back, not to paste a file into a terminal; a caller that wants the text imports
the package.

No path of the machine is printed: the project is named by its directory name,
and the index as the settings name it, relative to the project (rule 7 of
``DEVELOPMENT_RULES.md``, section 10 of the proposal).

Exit codes: ``0`` success, ``1`` the index is missing or stale when the command
needed it fresh, ``2`` the module could not do the work — a typed error printed
as one line, without a traceback.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

from .chunker import chunk_file
from .corpus import CorpusScan, Skip, scan_corpus
from .errors import CorpusError, IndexMissing, IndexStale, ProjectRagError
from .index import ProjectIndex, selftest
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
        The parser, with the four commands wired to their handlers.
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
    _add_sizes(build)
    build.set_defaults(handler=_build)

    search = commands.add_parser("search", help="the chunks nearest to a question")
    search.add_argument("query", help="the question, in the words of the caller")
    search.add_argument("--root", default=None, help="the project to search (default: .)")
    search.add_argument("-k", "--k", type=int, default=None, help="how many chunks (default: 5)")
    search.add_argument(
        "--embedder",
        default=None,
        choices=("hash", "ollama"),
        help="the embedder; it must be the one the index was built with",
    )
    search.set_defaults(handler=_search)

    status = commands.add_parser("status", help="what the index holds, and how it differs")
    status.add_argument("--root", default=None, help="the project to inspect (default: .)")
    _add_sizes(status)
    status.set_defaults(handler=_status)

    selftest_command = commands.add_parser(
        "selftest", help="index six small files, ask three questions, and clean up"
    )
    selftest_command.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=argparse.SUPPRESS,
        help="print the hits of every question",
    )
    selftest_command.set_defaults(handler=_selftest)

    return parser


def _add_sizes(command: argparse.ArgumentParser) -> None:
    """Add the flags that describe the index, and the embedder, to a command.

    Args:
        command: The subcommand to extend.  ``build`` and ``status`` share the
            four flags, because the question they answer is the same one: does
            the index on disk match these settings?
    """
    command.add_argument(
        "--chunk-chars", type=int, default=None, help="the size of one chunk, in characters"
    )
    command.add_argument(
        "--overlap-chars", type=int, default=None, help="how much of a chunk is repeated"
    )
    command.add_argument(
        "--embedder",
        default=None,
        choices=("hash", "ollama"),
        help="the embedder: hash for the fixture, ollama for the model",
    )


def _settings_of(args: argparse.Namespace) -> Settings:
    """Return the settings of one command: the environment, then the flags.

    Args:
        args: The parsed arguments.

    Returns:
        The settings, with the flags of the command applied on top of the
        environment.
    """
    settings = Settings.from_env(root=Path(args.root) if args.root else None)
    overrides = {
        name: getattr(args, name)
        for name in ("chunk_chars", "overlap_chars", "embedder")
        if getattr(args, name, None) is not None
    }
    return replace(settings, **overrides) if overrides else settings


def _build(args: argparse.Namespace) -> int:
    """Run ``build``: the index, or the cost of it.

    Args:
        args: The parsed arguments.

    Returns:
        The exit code: ``0`` when the index was written, or when a dry run
        reported what it would cost.
    """
    settings = _settings_of(args)
    index = ProjectIndex(settings=settings)
    report = index.build(dry_run=args.dry_run)

    scan = scan_corpus(settings)
    _print_corpus(scan, settings, report.chunks, report.embedded, report.reused)
    _print_skips(scan, verbose=args.verbose)

    if report.dry_run:
        print(f"dry run      nothing was written ({report.elapsed:.2f}s of reading and chunking)")
        return 0

    print(
        f"build        {report.files:,} files, {report.chunks:,} chunks, "
        f"{report.embedded:,} embedded, {report.reused:,} reused, {report.elapsed:.2f}s"
    )
    if report.written:
        print(f"wrote        {Path(settings.index_dir).as_posix()}")
    else:
        print(f"untouched    {Path(settings.index_dir).as_posix()} already matches the project")
    return 0


def _search(args: argparse.Namespace) -> int:
    """Run ``search``: the chunks nearest to one question.

    Args:
        args: The parsed arguments.

    Returns:
        The exit code: ``0`` when the question was answered, ``1`` when the index
        is missing or stale — the two cases where the answer would be a lie.
    """
    settings = _settings_of(args)
    index = ProjectIndex(settings=settings)

    try:
        hits = index.search(args.query, k=args.k)
    except (IndexMissing, IndexStale) as exc:
        print(f"search: {exc}", file=sys.stderr)
        return 1

    state = index.status()
    print(
        f'query        "{args.query}": {len(hits)} of {state.chunks:,} chunks, '
        f"embedder {state.embedder or settings.embedder_name}"
    )
    for hit in hits:
        score = 0.0 if hit.score is None else hit.score
        print(f"  {score:.3f}  {hit.location}")
        print(f"           {_short(hit.text)}")
    return 0


def _status(args: argparse.Namespace) -> int:
    """Run ``status``: what the index holds, and what the project looks like now.

    Args:
        args: The parsed arguments.

    Returns:
        The exit code: ``1`` when there is no index, or the index does not match
        the project that is on disk now.
    """
    settings = _settings_of(args)
    scan, plan, _, _ = _work(settings)
    _print_corpus(scan, settings, plan.chunks, plan.embedded, plan.reused)
    _print_skips(scan, verbose=args.verbose)

    state = ProjectIndex(settings=settings).status()
    shown = Path(settings.index_dir).as_posix()
    print()
    if not state.exists:
        print(f"index        no index at {shown}")
        print("hint         python -m RAG build")
        return 1

    print(f"index        {shown}: {state.files:,} files, {state.chunks:,} chunks")
    print(f"built        {state.built_at}")
    print(f"embedder     {state.embedder}")
    print(
        f"chunks       {state.chunk_chars:,} characters with {state.overlap_chars:,} of overlap"
    )
    if state.incompatible:
        print(f"incompatible {state.incompatible}")
        print("hint         remove the index directory to build it again with these settings")
        return 1

    print(
        f"changes      {len(plan.added)} added, {len(plan.changed)} changed, "
        f"{len(plan.removed)} removed, {len(plan.unchanged)} unchanged"
    )
    print(f"next build   would embed {plan.embedded:,} chunks and reuse {plan.reused:,}")
    if state.stale_files:
        shown_files = ", ".join(state.stale_files[:5])
        if len(state.stale_files) > 5:
            shown_files += f" and {len(state.stale_files) - 5} more"
        print(f"stale        {shown_files}")

    return 0 if plan.is_noop and state.is_fresh else 1


def _selftest(args: argparse.Namespace) -> int:
    """Run ``selftest``: the module's one command that needs nothing.

    Args:
        args: The parsed arguments.

    Returns:
        The exit code: ``0`` when every question found its file, ``2`` otherwise.
    """
    return 0 if selftest(verbose=args.verbose) else 2


def _work(settings: Settings) -> tuple[CorpusScan, IndexPlan, Manifest | None, float]:
    """Read the corpus, chunk it, and work out what a build would do.

    This is ``status``'s half of the work: it reads the manifest that exists and
    compares it with the project.  Since phase D a build does the same comparison
    and keeps what it can, so the line ``status`` prints about the next build is
    the work that build will do — before phase D it was a promise the build did
    not keep.

    Args:
        settings: The settings of the command.

    Returns:
        The corpus, the plan, the manifest of the index that exists (or
        ``None``), and the seconds the work took.

    Raises:
        CorpusError: The corpus cannot be read, or would make more chunks than
            ``Settings.max_chunks`` allows.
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


def _short(text: str, limit: int = 200) -> str:
    """Return *text* on one line, cut to *limit* characters.

    A terminal is shown whether the right file comes back, not the file: the
    search command prints a pointer and a taste of it, and a caller that wants
    the text imports the package.

    Args:
        text: The text of a chunk, with the newlines it has.
        limit: The characters to keep.

    Returns:
        The text on one line, with an ellipsis when it was cut.
    """
    body = " ".join(text.split())
    return body if len(body) <= limit else body[:limit] + "…"


def _print_corpus(
    scan: CorpusScan, settings: Settings, chunks: int, embedded: int, reused: int
) -> None:
    """Print the size of the corpus and the size of the index it would make.

    The project is named and not pathed: the name of a directory is what a report
    needs, and a path of the machine never leaves the machine.

    Args:
        scan: The corpus.
        settings: The settings of the command.
        chunks: The chunks the corpus makes at these sizes.
        embedded: The embedding calls the work costs.
        reused: The chunks that cost nothing.
    """
    name = Path(settings.root).expanduser().resolve().name or "the project"
    print(f"project      {name}: {scan.file_count:,} files, {scan.size_bytes:,} bytes")
    print(f"corpus       {scan.chars:,} characters, ~{scan.tokens:,} tokens (4 characters each)")
    print(
        f"chunks       {chunks:,} at {settings.chunk_chars:,} characters with "
        f"{settings.overlap_chars:,} of overlap"
    )
    print(f"embedder     {settings.embedder_name}")
    print(f"embedding    {embedded:,} calls, {reused:,} chunks reused")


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
