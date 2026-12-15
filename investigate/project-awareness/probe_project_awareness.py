#!/usr/bin/env python3
"""Probe: what does the agent pay today to know a project?

The question this probe answers is the denominator of the proposal: the
agent is aware of a project only through what it can put into a prompt,
and the prompt has a size.  The probe sizes the project and the prompt
against each other.

It is **read-only**: it reads files, counts them and prints.  It writes
nothing, starts no service and calls no model — the numbers can be
reproduced by running it again.

The token estimate is the agent's own rule, four characters per token,
the one in ``components/tokens.py`` (``CHARS_PER_TOKEN``).  It is an
estimate, and every table that uses it says so; the tokenizer of the
chat model would give a different number, and the comparison between the
tables is what the report uses, not the absolute value.

Usage::

    python investigate/project-awareness/probe_project_awareness.py
    python investigate/project-awareness/probe_project_awareness.py --path /some/project
    python investigate/project-awareness/probe_project_awareness.py --window 8192 --top-k 5
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

#: Characters per token in the estimate of the agent — ``components/tokens.py``.
CHARS_PER_TOKEN = 4

#: The context window the agent assumes when the setting is not given.
#: ``llm.context_length`` in ``components/config.py`` carries 8192 as its
#: example, and the measurement of the skills was made against it.
DEFAULT_WINDOW = 8192

#: Directories that are never part of what the agent should learn: they
#: are generated, or they are the history, or a copy of the interpreter.
PRUNE = {
    ".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache",
    ".ruff_cache", ".mypy_cache", "node_modules", ".idea", ".tox",
    "dist", "build", "site-packages",
}

CODE_SUFFIX = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift",
    ".sh", ".bash", ".zsh", ".ps1", ".pl", ".lua", ".sql", ".vue", ".scala",
}
DOC_SUFFIX = {".md", ".rst", ".txt", ".adoc", ".org"}
CONFIG_SUFFIX = {
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".lock",
    ".env", ".example", ".properties", ".xml",
}
DATA_SUFFIX = {
    ".csv", ".xlsx", ".xls", ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".pdf", ".zip", ".gz", ".tar", ".db", ".sqlite", ".sqlite3", ".parquet",
    ".pkl", ".npy", ".ico", ".woff", ".woff2", ".ttf",
}


# ---------------------------------------------------------------------------
# The files of the project
# ---------------------------------------------------------------------------

@dataclass
class Entry:
    """One file of the project, as the agent would have to read it."""

    path: str
    size: int
    chars: int = 0
    lines: int = 0
    binary: bool = False
    category: str = "other"

    @property
    def tokens(self) -> int:
        """The estimated tokens — the agent's rule, four characters per token."""
        return (self.chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def _is_binary(head: bytes) -> bool:
    """Return whether a file is binary, by the NUL byte the text files lack."""
    return b"\x00" in head


def _categorize(rel: str) -> str:
    """Put a path in one of the buckets of the report."""
    lowered = rel.lower()
    name = os.path.basename(lowered)
    suffix = os.path.splitext(lowered)[1]

    if "/tests/" in f"/{lowered}" or name.startswith("test_") or name.endswith("_test.py"):
        return "tests"
    if suffix in DOC_SUFFIX:
        return "docs"
    if suffix in CODE_SUFFIX:
        return "code"
    if suffix in CONFIG_SUFFIX:
        return "config"
    if suffix in DATA_SUFFIX:
        return "data"
    return "other"


def tracked_files(root: Path) -> list[str]:
    """Return the files of the project, relative to *root*.

    ``git ls-files`` is used when the directory is a repository: it is
    the project's own opinion of what belongs to it, and it excludes the
    generated files a walk would pick up.  A directory that is not a
    repository is walked, with the generated directories pruned.

    Args:
        root: The directory of the project.

    Returns:
        The relative paths, sorted.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True, check=True, text=False, timeout=60,
        )
        files = [f for f in out.stdout.decode("utf-8", "replace").split("\0") if f]
        if files:
            return sorted(files)
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        pass

    walked: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in PRUNE]
        for filename in filenames:
            walked.append(str((Path(dirpath) / filename).relative_to(root)))
    return sorted(walked)


def read_entry(root: Path, rel: str) -> Entry:
    """Read one file and measure it.

    A file that cannot be read is reported with what ``stat`` said and no
    characters: a measurement that skipped it silently would understate
    the project.

    Args:
        root: The directory of the project.
        rel: The relative path of the file.

    Returns:
        The entry.
    """
    full = root / rel
    try:
        size = full.stat().st_size
    except OSError:
        return Entry(path=rel, size=0, category=_categorize(rel))

    entry = Entry(path=rel, size=size, category=_categorize(rel))
    try:
        with open(full, "rb") as handle:
            head = handle.read(8000)
            entry.binary = _is_binary(head)
            if entry.binary:
                return entry
            blob = head + handle.read()
    except OSError:
        return entry

    text = blob.decode("utf-8", "replace")
    entry.chars = len(text)
    entry.lines = text.count("\n")
    return entry


def with_untracked_skills(root: Path, entries: list[Entry]) -> list[Entry]:
    """Add the pages of ``.torvalds/`` that git does not track.

    The skills of a project stay out of git — ``.gitignore`` names the
    folder — and the agent reads them from the disk all the same.  A
    measurement of what the project says about itself that left them out
    would report zero for the one channel the project uses to tell the
    agent how to work in it.

    Args:
        root: The directory of the project.
        entries: The files that are tracked.

    Returns:
        The entries, with the pages of ``.torvalds/`` added.
    """
    known = {e.path for e in entries}
    folder = root / ".torvalds"
    if not folder.is_dir():
        return entries

    extra: list[Entry] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if d not in PRUNE]
        for filename in filenames:
            if not filename.endswith(".md"):
                continue
            rel = str((Path(dirpath) / filename).relative_to(root))
            if rel not in known:
                extra.append(read_entry(root, rel))
    return entries + sorted(extra, key=lambda e: e.path)


# ---------------------------------------------------------------------------
# The tables
# ---------------------------------------------------------------------------

@dataclass
class Bucket:
    """A row of the inventory."""

    files: int = 0
    bytes: int = 0
    chars: int = 0
    lines: int = 0
    binary: int = 0

    def add(self, entry: Entry) -> None:
        """Add one file to the row."""
        self.files += 1
        self.bytes += entry.size
        if entry.binary:
            self.binary += 1
            return
        self.chars += entry.chars
        self.lines += entry.lines

    @property
    def tokens(self) -> int:
        """The estimated tokens of the row."""
        return (self.chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def human(number: float | int) -> str:
    """Return a number with the thousands separators of the report."""
    return f"{int(number):,}"


def rule(title: str) -> None:
    """Print the title of a table."""
    print()
    print(title)
    print("-" * len(title))


def table_prompt(root: Path, window: int) -> None:
    """Print what the agent is told about the project before it reads anything.

    The system prompt is the one channel that reaches the model without a
    tool call, so it is the only part of the awareness that is free.  The
    table renders it with the engine the orchestrator uses — no model is
    called, the prompt is a string — and it asks the engine the question a
    turn would ask, to see whether the answer survives.

    Args:
        root: The directory of the project.
        window: The context window the cost is measured against.
    """
    rule("0. What the agent is told before it reads anything")
    try:
        import sys
        sys.path.insert(0, str(root))
        from project_manager.prompt_engine import PromptTemplateEngine
        from project_manager.prompt_engine import PROJECT_CONTEXT_TEMPLATE
    except Exception as exc:  # noqa: BLE001 - a probe reports, it does not fail
        print(f"the prompt engine could not be imported: {type(exc).__name__}: {exc}")
        return

    try:
        engine = PromptTemplateEngine(str(root))
        prompt = engine.generate_prompt("")
    except Exception as exc:  # noqa: BLE001
        print(f"the prompt could not be rendered: {type(exc).__name__}: {exc}")
        return

    tokens = (len(prompt) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN
    print(f"the whole system prompt      ~{human(tokens):>6} tokens "
          f"({tokens / window * 100:.1f}% of the window)")

    marker = "### Registered Projects"
    tail = prompt[prompt.index(marker):].strip() if marker in prompt else ""
    project_tokens = (len(tail) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN
    print(f"of which about the project   ~{human(project_tokens):>6} tokens")
    print()
    print("  the project section, verbatim:")
    for line in (tail or "(none)").splitlines():
        print(f"    {line}")

    print()
    print("  and the blocks the engine would fill per turn:")
    try:
        engine.generate_prompt("what is this project?")
        print("    rendered for a question:  ok")
    except Exception as exc:  # noqa: BLE001 - this is the measurement
        print(f"    rendered for a question:  {type(exc).__name__}: {exc}")
    print(f"    (the active-project block is {len(PROJECT_CONTEXT_TEMPLATE)} characters of template,")
    print("     and the orchestrator calls build_system_prompt() without a question,")
    print("     so the block is rendered empty on every run)")


def table_inventory(entries: list[Entry], window: int) -> None:
    """Print what the project is made of, and what reading it would cost.

    Args:
        entries: The files of the project.
        window: The context window the cost is measured against.
    """
    buckets: dict[str, Bucket] = {}
    for entry in entries:
        buckets.setdefault(entry.category, Bucket()).add(entry)

    total = Bucket()
    for bucket in buckets.values():
        total.files += bucket.files
        total.bytes += bucket.bytes
        total.chars += bucket.chars
        total.lines += bucket.lines
        total.binary += bucket.binary

    rule("1. What the project is made of")
    print(f"{'category':<10}{'files':>8}{'bytes':>13}{'lines':>10}{'~tokens':>12}")
    for name in sorted(buckets, key=lambda n: buckets[n].tokens, reverse=True):
        bucket = buckets[name]
        print(
            f"{name:<10}{human(bucket.files):>8}{human(bucket.bytes):>13}"
            f"{human(bucket.lines):>10}{human(bucket.tokens):>12}"
        )
    print("-" * 53)
    print(
        f"{'total':<10}{human(total.files):>8}{human(total.bytes):>13}"
        f"{human(total.lines):>10}{human(total.tokens):>12}"
    )
    if total.binary:
        print(f"\n(the token and line counts leave out {total.binary} binary files)")

    print()
    print(f"Every character of the project as one prompt, against a {human(window)}-token window:")
    multiple = total.tokens / window if window else 0.0
    print(f"  {human(total.tokens)} tokens = {multiple:.0f} windows")
    print(f"  one request has one window: the project does not fit, by {multiple:.0f}x")


def table_chunks(
    entries: list[Entry], window: int, chunk_chars: int, overlap: int, top_k: int,
) -> None:
    """Print what an index of the project would cost to build and to use.

    The plan is one chunk of *chunk_chars* characters, and the next one
    starts *overlap* characters before the end of the one before it.  The
    number of chunks is the number of embedding calls, which is what the
    build pays; the retrieved tokens are what one question pays.

    Args:
        entries: The files of the project.
        window: The context window the cost is measured against.
        chunk_chars: The size of one chunk, in characters.
        overlap: How much of a chunk is repeated in the next one.
        top_k: How many chunks a question retrieves.
    """
    step = max(chunk_chars - overlap, 1)
    chunks = 0
    embedded_chars = 0
    for entry in entries:
        if entry.binary:
            continue
        embedded_chars += entry.chars
        if entry.chars <= chunk_chars:
            chunks += 1
        else:
            chunks += (entry.chars - overlap + step - 1) // step

    chunk_tokens = (chunk_chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN
    retrieved = chunk_tokens * top_k

    rule("2. What an index of it would cost")
    print(f"chunk size             {human(chunk_chars)} characters (~{human(chunk_tokens)} tokens)")
    print(f"overlap                {human(overlap)} characters")
    print(f"chunks                 {human(chunks)}")
    print(f"embedding calls        {human(chunks)}   (one per chunk, at build time)")
    print(f"characters embedded    {human(embedded_chars)}")
    print()
    print(f"one question retrieves {top_k} chunks = ~{human(retrieved)} tokens, "
          f"{retrieved / window * 100:.1f}% of a {human(window)}-token window")
    print()
    print("The build is paid once per change of the project; the retrieval is paid on every")
    print("question that asks for it.  The build is the expensive half, and it is not in the")
    print("prompt.")


def table_self_description(entries: list[Entry], window: int) -> None:
    """Print what the project already says about itself, and what it costs.

    The files that carry the conventions — the readme, the rules of the
    development, the docs, the bodies of the skills — are the ones a
    developer reads first.  They are also the ones nobody tells the agent
    to read, so the table is the size of the knowledge it does not have.

    The readme of a toolkit is documentation of that toolkit, not a page
    about the project: it is counted with the other markdown.  Only the
    pages at the root are the front page of the project.

    Args:
        entries: The files of the project.
        window: The context window the cost is measured against.
    """
    by_path = {e.path: e for e in entries}
    front_page = {
        "readme.md", "development_rules.md", "contributing.md", "changelog.md",
    }

    def is_front_page(path: str) -> bool:
        return "/" not in path and os.path.basename(path).lower() in front_page

    groups: dict[str, list[str]] = {
        "pages at the root": [p for p in by_path if is_front_page(p)],
        "docs/": [p for p in by_path if p.startswith("docs/") and p.endswith(".md")],
        "skills (.torvalds/)": [
            p for p in by_path if p.startswith(".torvalds/") and p.endswith(".md")
        ],
        "investigate/": [
            p for p in by_path if p.startswith("investigate/") and p.endswith(".md")
        ],
        "other markdown": [
            p for p in by_path
            if p.endswith(".md")
            and not is_front_page(p)
            and not p.startswith(("docs/", ".torvalds/", "investigate/"))
        ],
    }

    rule("3. What the project already says about itself")
    print(f"{'group':<22}{'files':>7}{'~tokens':>11}{'windows':>10}")
    group_total = 0
    for name, paths in groups.items():
        tokens = sum(by_path[p].tokens for p in paths if p in by_path)
        group_total += tokens
        windows = tokens / window if window else 0.0
        print(f"{name:<22}{human(len(paths)):>7}{human(tokens):>11}{windows:>9.2f}x")
    print("-" * 50)
    print(f"{'total':<22}{'':>7}{human(group_total):>11}"
          f"{group_total / window if window else 0.0:>9.2f}x")
    print()
    print("Not one line of this is in the system prompt today: the prompt carries the name of")
    print("the project, its type, a description and a path.  The rest is read when the model")
    print("asks for it, one file at a time, by a model that has to know which file to ask for.")


def table_discovery(entries: list[Entry], window: int, files_read: int) -> None:
    """Print the cost of the path the agent takes today to learn the project.

    Today the agent lists a directory and reads the files it believes it
    needs.  The listing is the cheap step and the only cheap one; the
    table shows what a listing costs, and what reading the largest code
    files costs, which is what a "let me look at the code" run does.

    Args:
        entries: The files of the project.
        window: The context window the cost is measured against.
        files_read: How many files a reading run opens.
    """
    listing = "\n".join(e.path for e in entries)
    listing_tokens = (len(listing) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN

    code = sorted(
        (e for e in entries if e.category == "code" and not e.binary),
        key=lambda e: e.tokens, reverse=True,
    )
    largest = code[:files_read]
    largest_tokens = sum(e.tokens for e in largest)
    sizes = sorted(e.tokens for e in code) or [0]
    median = sizes[len(sizes) // 2]
    mean = sum(sizes) / len(sizes)

    rule("4. What the path of today costs")
    print(f"one code file, the median     ~{human(median):>9} tokens "
          f"({median / window * 100:.0f}% of the window)")
    print(f"one code file, the mean       ~{human(mean):>9} tokens "
          f"({mean / window * 100:.0f}% of the window)")
    print(f"a listing of every path       ~{human(listing_tokens):>9} tokens "
          f"({listing_tokens / window * 100:.0f}% of the window)")
    print(f"the {files_read} largest code files       ~{human(largest_tokens):>9} tokens "
          f"({largest_tokens / window * 100:.0f}% of the window)")
    print()
    print("  those files, for the number:")
    for entry in largest:
        print(f"    {human(entry.tokens):>8} tokens  {entry.path}")
    print()
    print("A listing says where the files are; it does not say what is in them.  A file that is")
    print("opened is paid for the whole run, and then again in the memory of the session.")


def table_shape(root: Path, entries: list[Entry], window: int) -> None:
    """Print the shape of the project, and the size of a map of its symbols.

    A listing says where the files are; this says how they are organised
    and what names they define.  The symbol map is the text of one line
    per definition — ``path:line name`` — which is the smallest index of a
    project that still answers "where is this thing", and the number it
    costs is what a structural index would have to beat.

    Only Python is parsed.  Another language would need its own parser,
    and the number for one language is enough to size the channel.

    Args:
        root: The directory of the project.
        entries: The files of the project.
        window: The context window the cost is measured against.
    """
    import ast

    top: dict[str, list[Entry]] = {}
    for entry in entries:
        head = entry.path.split("/")[0] if "/" in entry.path else "(root files)"
        top.setdefault(head, []).append(entry)

    rule("5. The shape of it, and the map of its names")
    print(f"{'top level':<26}{'files':>7}{'~tokens':>11}")
    for name in sorted(top, key=lambda n: sum(e.tokens for e in top[n]), reverse=True)[:10]:
        group = top[name]
        print(f"{name:<26}{human(len(group)):>7}{human(sum(e.tokens for e in group)):>11}")

    symbols: list[str] = []
    parsed = 0
    failed = 0
    for entry in entries:
        if not entry.path.endswith(".py") or entry.binary:
            continue
        try:
            tree = ast.parse((root / entry.path).read_text(encoding="utf-8", errors="replace"))
            parsed += 1
        except (SyntaxError, OSError, ValueError):
            failed += 1
            continue
        for node in ast.walk(tree):
            name = None
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = node.name
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id.isupper():
                    name = target.id
            if name:
                symbols.append(f"{entry.path}:{node.lineno} {name}")

    map_text = "\n".join(symbols)
    map_tokens = (len(map_text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN
    print()
    print(f"python files parsed        {human(parsed)}" + (f"  ({failed} unparsable)" if failed else ""))
    print(f"named definitions          {human(len(symbols))}")
    print(f"a map of them              ~{human(map_tokens)} tokens "
          f"({map_tokens / window:.0f} windows)")
    print()
    print("The map is the whole project's names in one text.  It is too big for a prompt and")
    print("small enough for a file that a tool searches: it is the middle ground between the")
    print("listing, which has no names in it, and the code, which has nothing else.")


def main(argv: list[str] | None = None) -> int:
    """Run the probe and print the tables.

    Args:
        argv: The command line, or ``None`` for ``sys.argv``.

    Returns:
        The exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", default=".", help="the project to measure (default: .)")
    parser.add_argument("--window", type=int, default=DEFAULT_WINDOW,
                        help=f"the context window in tokens (default: {DEFAULT_WINDOW})")
    parser.add_argument("--chunk-chars", type=int, default=2000,
                        help="the size of one chunk in characters (default: 2000)")
    parser.add_argument("--overlap", type=int, default=200,
                        help="the overlap of two chunks in characters (default: 200)")
    parser.add_argument("--top-k", type=int, default=5,
                        help="the chunks a question retrieves (default: 5)")
    parser.add_argument("--files", type=int, default=5,
                        help="the files a reading run opens (default: 5)")
    parser.add_argument("--exclude", action="append", default=[], metavar="PREFIX",
                        help="leave out the paths with this prefix (repeatable)")
    args = parser.parse_args(argv)

    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    entries = with_untracked_skills(root, [read_entry(root, rel) for rel in tracked_files(root)])
    if args.exclude:
        entries = [
            e for e in entries
            if not any(e.path.startswith(prefix) for prefix in args.exclude)
        ]

    print("=" * 78)
    print("What does the agent pay to know a project?")
    print("=" * 78)
    print(f"project        {root.name}")
    print(f"files          {human(len(entries))}")
    print(f"window         {human(args.window)} tokens")
    print(f"estimate       {CHARS_PER_TOKEN} characters per token (components/tokens.py)")

    table_prompt(root, args.window)
    table_inventory(entries, args.window)
    table_chunks(entries, args.window, args.chunk_chars, args.overlap, args.top_k)
    table_self_description(entries, args.window)
    table_discovery(entries, args.window, args.files)
    table_shape(root, entries, args.window)

    print()
    print("=" * 78)
    print("Read-only probe: nothing was written, and no model was called.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
