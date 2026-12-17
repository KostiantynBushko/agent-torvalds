"""The suite of the package, and nothing of the repository's own.

These tests import the package and not the project: no ``conftest.py`` of the
root, no ``components``, no database, no network, no model (rule R6).  They are
also reached by the repository suite, because ``RAG/tests`` is in
``testpaths`` of ``pytest.ini``.

A package, and not a bare directory, so that the fixtures below are imported
the way the repository's toolkits import theirs — and so that the name of
every module is unique among the seven hundred test modules of the project.
"""
