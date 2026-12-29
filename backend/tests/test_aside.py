"""Files that do not get into the map. An edit must not look safe because of them."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from codeatlas.analysis.detect import Desk
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.api import app
from codeatlas.indexing.aside import decoded
from codeatlas.indexing.engine import index
from codeatlas.indexing.ingest import extract
from codeatlas.indexing.store import load

WORDS = "def far(a, b):\n    return a != b\n\n\ndef near_enough(a):\n    return a\n"
CALLER = "from words import far\n\n\ndef check(a):\n    # Größe\n    return far(a, 1)\n"
NOTEBOOK = json.dumps(
    {
        "cells": [
            {"cell_type": "code", "source": ["from words import far\n", "far(1, 2)"]}
        ]
    }
)


@pytest.fixture(autouse=True)
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    monkeypatch.delenv("CODEATLAS_MODEL", raising=False)


def imported(tmp_path, files):
    """A project as it comes out of a ZIP."""
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w") as z:
        for path, text in files.items():
            z.writestr("project/" + path, text)
    root = tmp_path / "unpacked"
    root.mkdir()
    return index(extract(pack, root))


def without(g, path="words.py", first="def far", last="def near_enough"):
    text = g.sources[path]
    text = text[: text.index(first)] + (text[text.index(last) :] if last else "")
    return analyse(g, [Draft(path=path, text=text)]), {path: text}


@pytest.mark.parametrize("encoding", ["cp1252", "utf-16", "utf-8-sig", "utf-16-le"])
def test_a_caller_is_found_in_every_encoding(tmp_path, encoding):
    g = imported(tmp_path, {"words.py": WORDS, "caller.py": CALLER.encode(encoding)})
    assert g.sources["caller.py"] == CALLER and not g.errors
    a, _ = without(g)
    assert {b.path for b in a.breaks} == {"caller.py"} and a.unloaded and a.complete


@pytest.mark.parametrize(
    "path, text",
    [
        ("large.py", CALLER + "# filler\n" * 120_000),
        ("build/release.py", CALLER),
        ("dist/tool.py", CALLER),
        ("vendor/ours/check.py", CALLER),
        ("notes.ipynb", NOTEBOOK),
    ],
)
def test_no_edit_is_safe_while_a_file_outside_the_map_uses_it(tmp_path, path, text):
    g = imported(tmp_path, {"words.py": WORDS, "main.py": "print(1)\n", path: text})
    assert path not in g.sources and path in g.aside
    a, texts = without(g)
    assert not a.complete and a.risk.level != "Low" and a.risk.score
    assert [u.path for u in a.unknowns if u.kind == "unopened"] == [path]
    # The model is told as well that something it cannot see uses this.
    assert any(path in u for u in Desk(g, texts).lacking())
    # What nobody uses can still go.
    a, _ = without(g, first="def near_enough", last="")
    assert not [u for u in a.unknowns if u.kind == "unopened"]


def test_other_languages_count_when_the_name_says_enough(tmp_path):
    view = "<script>\nimport { formatPrice, sum } from './prices'\n</script>\n"
    server = 'package main\n// sum formatPrice\nvar at = "/api/prices"\n'
    g = imported(
        tmp_path,
        {
            "prices.js": "export function formatPrice(a) { return a }\n"
            "export function sum(a, b) { return a + b }\n",
            "Shop.vue": view,
            "main.go": server,
        },
    )
    named = {}
    for name in ("formatPrice", "sum"):
        rows = g.sources["prices.js"].splitlines(True)
        text = "".join(r for r in rows if name not in r)
        a = analyse(g, [Draft(path="prices.js", text=text)])
        named[name] = [u.path for u in a.unknowns if u.kind == "unopened"]
    # "sum" can be anything in Go. In Vue it is the one of the file it imports.
    assert named == {"formatPrice": ["Shop.vue", "main.go"], "sum": ["Shop.vue"]}


def test_what_a_tool_wrote_or_downloaded_is_no_caller(tmp_path):
    g = imported(
        tmp_path,
        {
            "words.py": WORDS,
            "dist/app.min.js": "far(1)",
            "dist/bundle.js": "far(1);" * 2_000,
            "node_modules/x/build/far.js": "words.far(1)",
            "build/node_modules/x.js": "words.far(1)",
        },
    )
    assert not g.aside


def test_what_is_not_even_searched_is_said(tmp_path, monkeypatch):
    monkeypatch.setattr("codeatlas.indexing.aside.SEARCHED", 2_000_000)
    files = {"words.py": WORDS, "huge.py": CALLER + "# filler\n" * 300_000}
    g = imported(tmp_path, files)
    assert not g.aside and g.errors == ["huge.py: larger than 2 MB"]
    assert not without(g)[0].complete


def test_names_are_kept_with_the_map_and_looked_up_again(tmp_path):
    root = tmp_path / "live"
    (root / "build").mkdir(parents=True)
    (root / "words.py").write_text(WORDS)
    (root / "build" / "x.py").write_text("print(1)\n")
    g = index(root)
    assert load(g.id).aside == g.aside and "far" not in g.aside["build/x.py"].names
    (root / "build" / "x.py").write_text(CALLER)
    assert index(root).aside["build/x.py"].names["far"] == 1


def test_a_file_keeps_its_encoding_when_it_is_saved(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    file = root / "caller.py"
    with TestClient(app) as client:
        for raw in (
            CALLER.encode("cp1252"),
            CALLER.replace("\n", "\r\n").encode("utf-16"),
            CALLER.encode("utf-8-sig"),
        ):
            file.write_bytes(raw)
            g = index(root)
            body = {"repo": g.id, "path": "caller.py", "original": CALLER}
            text = CALLER.replace("check", "tested")
            assert client.put("/source", json=body | {"text": text}).status_code == 200
            assert decoded(file.read_bytes()) == (text, *decoded(raw)[1:])
            assert (b"\r" in file.read_bytes()) == (b"\r" in raw)
        file.write_bytes(CALLER.encode("cp1252"))
        index(root)
        done = client.put("/source", json=body | {"text": CALLER + "# 語\n"})
        assert done.status_code == 400 and "cp1252" in done.json()["detail"]
        assert file.read_bytes() == CALLER.encode("cp1252")


def test_what_is_no_text_is_not_guessed_at():
    with pytest.raises(UnicodeError):
        decoded(b"\x00\xff\x00\x81" * 9 + b"\x00\x00\xfe")
    assert (
        decoded(b"# coding: koi8-r\nx = '\xc1'\n")[0] == "# coding: koi8-r\nx = 'а'\n"
    )
