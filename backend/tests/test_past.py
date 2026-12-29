"""The samples have earlier versions to look at, although they come without Git."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeatlas.analysis import remote
from codeatlas.api import app
from codeatlas.indexing import past, samples
from codeatlas.indexing.engine import VERSION
from codeatlas.indexing.store import repos

SMALL = ["sample-shop", "sample-payroll", "sample-banking", "sample-payments"]


@pytest.mark.parametrize("key", SMALL)
def test_every_version_can_be_read_and_differs(key):
    versions = [
        remote.version(past.PREFIX + key, c.sha).files for c in past.commits(key)
    ]
    assert len(versions) > 3
    assert all(a != b for a, b in zip(versions, versions[1:]))
    assert versions[-1] == past.files(key)
    # Nobody may take the example for how the sample was really made.
    assert "example" in past.about(key)[0]


@pytest.mark.parametrize("key", [k for k in samples.SAMPLES if k not in SMALL])
def test_the_projects_of_others_have_their_real_commits(key):
    text, link = past.about(key)
    assert past.commits(key) and "example" not in text
    assert link.startswith("https://github.com/")


def test_history_of_a_sample_through_the_api(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    with TestClient(app) as client:
        job = client.post("/repos/sample?name=sample-banking").json()
        while job["state"] not in ("done", "failed"):
            job = client.get("/jobs/" + job["id"]).json()
        repo = repos()[0]["id"]
        commits = client.get("/git/snapshots", params={"repo": repo}).json()
        assert commits[-1]["message"] == "Screen suspicious transfers before paying"
        first, last = commits[0]["sha"], commits[-1]["sha"]
        frame = client.get("/git/snapshot/" + first, params={"repo": repo}).json()
        assert len(frame["files"]) == 4 and frame["about"]
        changes = client.get(
            "/git/compare", params={"repo": repo, "base": first, "head": last}
        ).json()["changes"]
        assert any("FraudCheck" in c["label"] for c in changes)
        report = client.post(
            "/report", json={"repo": repo, "ids": [], "base": first, "head": last}
        )
        assert report.status_code == 200
        unknown = client.get("/git/snapshot/" + "0" * 40, params={"repo": repo})
        assert unknown.status_code == 404


@pytest.mark.parametrize("key", [k for k, s in samples.SAMPLES.items() if s.large])
def test_the_ready_made_map_is_what_the_parsers_would_make_now(key):
    """When this fails, run: python scripts/samples.py maps"""
    made = samples.ready(samples.SAMPLES[key])
    assert made and made.version == VERSION
    fresh = samples.made_now(samples.SAMPLES[key])
    skip = {"timings"}
    assert made.model_dump(exclude=skip) == fresh.model_dump(exclude=skip)


def test_the_use_case_in_cobol_shows_what_the_home_page_says():
    """docs/USE_CASES.md and the first card describe this report."""
    from codeatlas.analysis.report import build
    from codeatlas.analysis.rules import rules_in
    from codeatlas.indexing import samples

    g = samples.graph("sample-carddemo")
    place = "CBACT04C.1300-COMPUTE-INTEREST"
    here = next(n for n in g.nodes.values() if n.qualname == place)
    found = build(g, [here.id])
    said = [r.text for r in found.impact.reasons]
    assert "It leads to a write to TRANSACT-FILE" in said
    assert "1 entry point depends on it: INTCALC" in said
    assert (found.impact.level, found.missing) == ("High", 3)
    assert any(t.startswith("14 other programs read the data it writes") for t in said)
    # What the guide says is what the screen shows.
    guide = (Path(__file__).parents[2] / "docs/USE_CASES.md").read_text()
    assert f"**{found.impact.risk} of 100**" in guide
    assert any("/ 1200" in r.text for r in rules_in(g, here, own=True))
