"""What the Trust and History screens report."""

import subprocess

from codeatlas.analysis.history import commits
from codeatlas.analysis.intel import link_breakdown
from codeatlas.indexing.engine import index

SOURCE = """
import json
from unittest import TestCase


class Checks(TestCase):
    def test_save(self, store):
        json.dumps({})
        self.assertEqual(1, 1)
        self.thing.run()
        store.save()
"""


def test_links_into_libraries_are_not_counted_as_unknown(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "checks.py").write_text(SOURCE)

    found = link_breakdown(index(project, persist=False))

    # The two imports and the base class, json.dumps and self.assertEqual.
    assert found["outside"] == 5
    # Nothing says what self.thing or store are.
    assert found["unknown"] == 2


def test_history_covers_only_the_project_folder(tmp_path):
    def git(*args):
        subprocess.run(
            ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t"]
            + list(args),
            check=True,
            capture_output=True,
        )

    git("init")
    for folder in ("first", "second"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.py").write_text("x = 1\n")
        git("add", ".")
        git("commit", "-m", "add " + folder)

    assert [c.message for c in commits(tmp_path / "first")] == ["add first"]
    assert len(commits(tmp_path)) == 2
