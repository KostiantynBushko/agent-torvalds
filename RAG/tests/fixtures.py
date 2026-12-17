"""The corpus the tests are written against: made, not shipped.

A generator that writes the corpus into ``tmp_path`` answers the sixth open
question of the proposal, and answers it this way: nothing inside the package
looks like source that is not.  A ``fixtures/`` directory of six small files is
a directory that is indexed, copied, edited and eventually mistaken for code.

Every number in :data:`EXPECTED` is arithmetic, and the arithmetic is written
beside it, so that a change to the chunker fails a test that says why.

The corpus at the default ``chunk_chars=1000``, ``overlap_chars=100``::

    alpha.py      30 lines of "0123456789\\n"      330 chars  1 chunk   lines 1-30
    notes.md      "x" * 50                          50 chars  1 chunk   lines 1-1
    long.txt      "abc" * 400                    1200 chars  2 chunks  [0,1000) [900,1200)
    boundary.txt  "A" * 950 + "\\n" + "B" * 200     1151 chars  2 chunks  [0,951) [851,1151)
    sub/inner.py  "def double(value):" and its body 40 chars  1 chunk   lines 1-2
    unicode.txt   "héllo wörld — ünïcode\\n"         22 chars  1 chunk   lines 1-1
    empty.txt     ""                                0 chars  0 chunks

and the paths that are left out, one of each: ``.env`` and ``secret.pem``
(denied), ``binary.bin`` (a NUL byte), ``broken.txt`` (not UTF-8),
``tests/test_sample.py`` and ``investigate/notes.md`` (excluded), and
``node_modules`` (a generated directory, counted once by the walk).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class Expectation:
    """What the fixture corpus is, in numbers.

    Attributes:
        files: The files that are indexed.
        chunks: The chunks they make at the default sizes.
        chars: The characters of the corpus.
        tokens: The estimated tokens of the corpus, four characters each.
        chunk_counts: The chunks of each file, by path.
    """

    files: int
    chunks: int
    chars: int
    tokens: int
    chunk_counts: Mapping[str, int] = field(default_factory=dict)


#: The arithmetic of the module docstring, as a value the tests compare with.
EXPECTED = Expectation(
    files=7,
    chunks=8,
    chars=330 + 50 + 1200 + 1151 + 40 + 22,
    tokens=(330 + 50 + 1200 + 1151 + 40 + 22 + 3) // 4,
    chunk_counts={
        "alpha.py": 1,
        "notes.md": 1,
        "long.txt": 2,
        "boundary.txt": 2,
        "sub/inner.py": 1,
        "unicode.txt": 1,
        "empty.txt": 0,
    },
)

#: The skips of the fixture corpus, by reason, at the default settings.
EXPECTED_SKIPS = {
    "excluded": 2,
    "ignored_dir": 1,
    "denied": 2,
    "outside_root": 0,
    "symlink_dir": 0,
    "not_a_file": 0,
    "too_large": 0,
    "binary": 1,
    "unreadable": 1,
}


def write_tree(root: Path, files: Mapping[str, str | bytes]) -> None:
    """Write a mapping of relative paths to content under *root*.

    Args:
        root: The directory to write into, created when it does not exist.
        files: The path and the content of each file.  A ``bytes`` value is
            written as bytes, which is how a binary or a broken file is made.
    """
    for rel, content in files.items():
        full = root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            full.write_bytes(content)
        else:
            full.write_text(content, encoding="utf-8", newline="")


def write_corpus(root: Path) -> None:
    """Write the fixture corpus of the module docstring.

    Args:
        root: The directory of the project, created when it does not exist.
    """
    write_tree(
        root,
        {
            "alpha.py": "0123456789\n" * 30,
            "notes.md": "x" * 50,
            "long.txt": "abc" * 400,
            "boundary.txt": "A" * 950 + "\n" + "B" * 200,
            "sub/inner.py": "def double(value):\n    return value * 2\n",
            "unicode.txt": "héllo wörld — ünïcode\n",
            "empty.txt": "",
            ".env": "TOKEN=1\n",
            "secret.pem": "-----BEGIN PRIVATE KEY-----\n",
            "binary.bin": b"\x00\x01\x02\x03",
            "broken.txt": b"\xff\xfe not utf-8 \xff",
            "tests/test_sample.py": "def test_nothing():\n    assert True\n",
            "investigate/notes.md": "an investigation\n",
            "node_modules/pkg/index.js": "module.exports = 1;\n",
        },
    )
