#!/usr/bin/env python3
"""Probe: what stands between this tree and a Debian package?

Read-only.  It reads files, asks the local apt index and dpkg one question
each, and prints.  It writes nothing, installs nothing, and touches no
service.

    python3 investigate/debian-package/probe_packaging_readiness.py

Every number in INVESTIGATION_REPORT.md comes from this output.

Paths of the machine are printed as ``~`` and ``<repo>``: the operator's home
directory and account name must not leave the machine, and a probe that
prints them into a report would carry them out.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# the tree is reached through a symlink on this machine, so the probe
# resolves it: a sanitizer that knows only one spelling of the path
# leaks the other.
REPO = Path(os.path.realpath(__file__)).parents[2]
HOME = Path(os.path.realpath(Path.home()))
VENV = REPO / ".venv"

# Names that do not follow the "python3-<distinfo name>" rule of the archive,
# or that the archive spells differently.
APT_NAME = {
    "pyyaml": "python3-yaml",
    "psycopg2-binary": "python3-psycopg2",
    "psycopg": "python3-psycopg",
    "pgvector": "python3-pgvector",
    "mysql-connector-python": "python3-mysql.connector",
    "sqlalchemy": "python3-sqlalchemy",
    "llama-index-core": "python3-llama-index",
    "llama-index": "python3-llama-index",
}


def sanitize(text: str) -> str:
    """The operator's paths never leave the machine."""
    for raw, shown in ((str(HOME), "~"), (str(REPO), "<repo>")):
        text = text.replace(raw, shown)
    return text


def say(text: str = "") -> None:
    print(sanitize(text))


def rule(title: str) -> None:
    say()
    say(f"--- {title} " + "-" * max(0, 68 - len(title)))


def run(argv: list[str], *, cwd: Path | None = None) -> str:
    """Run a read-only query, and give back its first line of answer."""
    try:
        done = subprocess.run(
            argv,
            cwd=str(cwd or REPO),
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover
        return f"<failed: {type(exc).__name__}>"
    return (done.stdout or done.stderr).strip()


# ---------------------------------------------------------------------------
# 1.  The machine this would be built on
# ---------------------------------------------------------------------------


def environment() -> None:
    rule("the machine")
    for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
        if line.startswith(("PRETTY_NAME=", "VERSION_ID=")):
            say("  " + line.replace('"', ""))
    say(f"  /usr/bin/python3 (the system one): {run(['/usr/bin/python3', '-V'])}")
    venv_python = VENV / "bin" / "python"
    if venv_python.exists():
        say(f"  the venv's python:        {run([str(venv_python), '-V'])}")
    say(f"  the interpreter running this probe: {sys.version.split()[0]}")
    for tool in ("dpkg-buildpackage", "debhelper", "dh_virtualenv", "dpkg-deb"):
        found = shutil.which(tool)
        say(f"  {tool:<20} {'present' if found else 'absent'}")


# ---------------------------------------------------------------------------
# 2.  The declared dependencies, and what the archive can supply
# ---------------------------------------------------------------------------


def declared_requirements() -> list[str]:
    """The top-level distributions of requirements.txt, in order."""
    names: list[str] = []
    for raw in (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.split(r"[<>=!~\[; ]", line, maxsplit=1)[0].strip()
        if name and name.lower() not in {n.lower() for n in names}:
            names.append(name)
    return names


def apt_candidate(package: str) -> str:
    out = run(["apt-cache", "policy", package])
    match = re.search(r"Candidate:\s*(\S+)", out)
    return match.group(1) if match else ""


def dependencies() -> None:
    rule("the declared dependencies against the apt index")
    names = declared_requirements()
    in_archive: list[str] = []
    missing: list[str] = []
    for name in names:
        package = APT_NAME.get(name.lower()) or ("python3-" + name.lower())
        version = apt_candidate(package)
        if version:
            in_archive.append(name)
            say(f"  {name:<42} {package:<28} {version}")
        else:
            missing.append(name)
            say(f"  {name:<42} {package:<28} <not in the index>")
    say()
    say(f"  declared distributions: {len(names)}")
    say(f"  the archive can supply: {len(in_archive)}")
    say(f"  the archive cannot:     {len(missing)}")
    say("  and cannot, among them: " + ", ".join(missing))


# ---------------------------------------------------------------------------
# 3.  The closure that has to ship with it
# ---------------------------------------------------------------------------


def closure() -> None:
    rule("the closure a package would have to carry")
    site = next(iter(VENV.glob("lib/python*/site-packages")), None)
    if site is None:
        say("  no venv beside the tree - the closure cannot be measured here")
        return
    dists = sorted(site.glob("*.dist-info"))
    say(f"  distributions installed in the venv: {len(dists)}")
    sizes = []
    for entry in site.iterdir():
        if entry.is_dir() and entry.name.endswith((".dist-info", "__pycache__")):
            continue
        total = 0
        for root, _dirs, files in os.walk(entry):
            for name in files:
                try:
                    total += os.lstat(os.path.join(root, name)).st_size
                except OSError:
                    pass
        sizes.append((total, entry.name))
    sizes.sort(reverse=True)
    total = sum(size for size, _ in sizes)
    say(f"  on disk: {total / 1024 / 1024:.0f} MiB")
    say("  the largest five:")
    for size, name in sizes[:5]:
        say(f"    {size / 1024 / 1024:6.0f} MiB  {name}")

    lock = REPO / "requirements-ci.lock"
    if lock.exists():
        text = lock.read_text(encoding="utf-8", errors="replace")
        pinned = len(re.findall(r"^[A-Za-z0-9_.\-]+\s*==", text, re.M))
        hashes = len(re.findall(r"--hash=sha256:", text))
        say(f"  {lock.name}: {pinned} pins, {hashes} hashes")


# ---------------------------------------------------------------------------
# 4.  The source that must ship, and the source that must not
# ---------------------------------------------------------------------------


def tracked(pattern_in: str, pattern_out: str, label: str) -> None:
    out = run(["git", "ls-files", "-z"])
    paths = [p for p in out.split("\0") if p]
    sizes = 0
    kept = 0
    for rel in paths:
        keep = re.search(pattern_in, rel) and not re.search(pattern_out, rel)
        if not keep:
            continue
        try:
            sizes += (REPO / rel).stat().st_size
            kept += 1
        except OSError:
            pass
    say(f"  {label:<52} {kept:5d} files  {sizes / 1024 / 1024:6.2f} MiB")


def source() -> None:
    rule("the source: what ships and what stays behind")
    everything = r"."
    tracked(everything, r"$^", "everything tracked")
    tracked(everything, r"^(tests|investigate|docs|wiki|deploy|\.github)/", "a package would ship")
    tracked(r"^(tests|investigate|docs|wiki|deploy|\.github)/", r"$^", "left behind: tests, investigations, docs")


# ---------------------------------------------------------------------------
# 5.  The import surface: what a wrapper has to put on sys.path
# ---------------------------------------------------------------------------


def entry_imports() -> None:
    rule("the entry point's imports: the tree is the package")
    entry = REPO / "agent-torvalds.py"
    tree = ast.parse(entry.read_text(encoding="utf-8"))
    tops: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                tops.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            tops.add(node.module.split(".")[0])
    stdlib = set(sys.stdlib_module_names)
    local, third = [], []
    for name in sorted(tops):
        if name in stdlib:
            continue
        if (REPO / name).exists() or (REPO / f"{name}.py").exists():
            local.append(name)
        else:
            third.append(name)
    say(f"  modules of this repository the entry point imports: {len(local)}")
    say("    " + ", ".join(local))
    say(f"  third-party top-level modules: {len(third)}")
    say("    " + ", ".join(third))
    say()
    say("  run from a foreign cwd, with no PYTHONPATH:")
    probe = run(
        [sys.executable, "-c", "import components"],
        cwd=Path("/tmp"),
    ).splitlines()
    say("    " + (probe[-1] if probe else "<no output>"))
    say("  (python puts the directory of the script on sys.path, so the tree")
    say("   works from any cwd only while the entry script sits beside it)")


# ---------------------------------------------------------------------------
# 6.  Where it writes when it runs - a package installs, a user runs
# ---------------------------------------------------------------------------


def runtime_paths() -> None:
    rule("the paths it writes at run time")
    patterns = {
        "the configuration": r'Path\("~?/?\.config"\)|"\.config"',
        "the state file": r"XDG_STATE_HOME|\.local/state|\"state.json\"",
        "the cache": r'"\.cache"\s*/\s*"torvalds"',
        "the log directory": r"~\.torvalds/logs|DEFAULT_LOG_DIR|TORVALDS_LOG_DIR",
        "XDG_CONFIG_HOME honoured": r"XDG_CONFIG_HOME",
        "XDG_STATE_HOME honoured": r"XDG_STATE_HOME",
    }
    sources = []
    for root in ("core", "components", "project_manager", "chat_manager", "RAG"):
        sources.extend(sorted((REPO / root).rglob("*.py")))
    sources.append(REPO / "agent_cache_system.py")
    for label, pattern in patterns.items():
        hits = []
        for path in sources:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "/tests/" in path.as_posix():
                continue
            if re.search(pattern, text):
                hits.append(path.relative_to(REPO).as_posix())
        where = ", ".join(hits[:3]) + (" ..." if len(hits) > 3 else "")
        say(f"  {label:<28} {len(hits):3d} file(s)  {where}")


# ---------------------------------------------------------------------------
# 7.  The programs of the machine it reaches for
# ---------------------------------------------------------------------------


def external_programs() -> None:
    rule("the programs it invokes, and who owns them")
    names: dict[str, int] = {}
    for root in ("core", "components", "project_manager", "chat_manager", "RAG", "toolkits"):
        for path in (REPO / root).rglob("*.py"):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for name in re.findall(r"shutil\.which\(\s*[\"']([A-Za-z0-9_.\-]+)[\"']", text):
                names[name] = names.get(name, 0) + 1
            for name in re.findall(r"subprocess\.(?:run|Popen|check_output)\(\s*\[\s*[\"']([A-Za-z0-9_.\-]+)[\"']", text):
                names[name] = names.get(name, 0) + 1
    say(f"  distinct programs named: {len(names)}")
    for name, count in sorted(names.items(), key=lambda kv: (-kv[1], kv[0])):
        found = shutil.which(name)
        if not found:
            say(f"    {name:<16} x{count:<3} absent")
            continue
        owner = run(["dpkg-query", "-S", os.path.realpath(found)]).splitlines()
        package = owner[0].split(":", 1)[0] if owner and ":" in owner[0] else "<not owned by a package>"
        say(f"    {name:<16} x{count:<3} {package}")


# ---------------------------------------------------------------------------
# 8.  The part of the agent that asks for root
# ---------------------------------------------------------------------------


def escalation() -> None:
    rule("the agent's own privilege: a packaged tool that asks for root")
    patterns = {
        r"pkexec": "pkexec",
        r"\bsudo\b": "sudo",
        r"apt-get|apt\s+install": "apt",
    }
    for pattern, label in patterns.items():
        hits = []
        for path in list((REPO / "toolkits").rglob("*.py")) + list((REPO / "core").rglob("*.py")):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "/tests/" in path.as_posix():
                continue
            if re.search(pattern, text):
                hits.append(path.relative_to(REPO).as_posix())
        say(f"  {label:<8} named in {len(hits):2d} file(s)")
        for hit in hits[:4]:
            say(f"    {hit}")


def compression() -> None:
    """What the payload weighs once the .deb compresses it.

    Slow, so it is not part of the default run: pass --compress.  The tar
    file is written to the temporary directory of the machine and removed
    again; nothing in the repository is touched.
    """
    rule("the payload, compressed the way a .deb compresses it")
    site = next(iter(VENV.glob("lib/python*/site-packages")), None)
    if site is None:
        say("  no venv beside the tree")
        return
    import tempfile

    target = Path(tempfile.gettempdir()) / "probe-payload.tar.zst"
    plain = sum(
        os.lstat(os.path.join(root, name)).st_size
        for root, _dirs, files in os.walk(site)
        for name in files
        if not os.path.islink(os.path.join(root, name))
    )
    try:
        run([
            "sh", "-c",
            f"tar -C {str(site)!r} -cf - . | zstd -3 -q -o {str(target)!r}",
        ], cwd=Path(tempfile.gettempdir()))
        packed = target.stat().st_size
    except OSError:
        say("  zstd or tar is not here; the compressed size cannot be measured")
        return
    finally:
        target.unlink(missing_ok=True)
    say(f"  site-packages, uncompressed: {plain / 1024 / 1024:6.0f} MiB")
    say(f"  packed with tar + zstd -3:   {packed / 1024 / 1024:6.0f} MiB")
    say(f"  ratio: {packed / plain:.2f}")
    say("  (the .deb carries this plus the source, about 6 MiB)")


def main() -> int:
    say("Probe: Debian packaging readiness - read-only, prints only.")
    environment()
    dependencies()
    closure()
    source()
    entry_imports()
    runtime_paths()
    external_programs()
    escalation()
    if "--compress" in sys.argv[1:]:
        compression()
    say()
    say("--- end of the measurement " + "-" * 44)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
