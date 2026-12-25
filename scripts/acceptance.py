"""Run the demonstration against the real FastAPI application, including offline mode."""

import os
from statistics import quantiles
from time import perf_counter
from urllib.parse import quote

from codeatlas.api import app
from codeatlas.indexing.store import load, repos
from fastapi.testclient import TestClient

os.environ.pop("CODEATLAS_MODEL", None)
os.environ["CODEATLAS_ENABLE_WORKSPACE"] = "1"
client = TestClient(app)
keys = {r["name"]: r["id"] for r in repos()}


def get(url, repo, **params):
    r = client.get(url, params={"repo": repo, **params})
    r.raise_for_status()
    return r.json()


def post(path, repo, **params):
    r = client.post(path, json={"repo": repo, **params})
    r.raise_for_status()
    return r.json()


def demo():
    repo = keys["transactions"]
    g = load(repo)
    ids = {n.name: i for i, n in g.nodes.items()}
    start, end, core = (
        ids["POST /transactions"],
        ids["TRANSACTIONS"],
        ids["post_transaction"],
    )
    for level in range(4):
        assert get(f"/repos/{repo}/atlas", repo, level=level)["nodes"]
    chart = get("/flow/cfg/" + quote(core, safe=""), repo)
    assert chart["stops"]
    n = g.nodes[core]
    assert get("/locate", repo, path=n.path, line=n.start_line)["id"] == core
    assert "def post_transaction" in get("/source", repo, path=n.path)["text"]
    paths = get("/paths", repo, **{"from": start, "to": end})
    assert paths[0]["directed"] and paths[0]["steps"][-1]["kind"] == "WRITES"
    assert start in post("/impact", repo, ids=[core])["entries"]
    for mode in ["Dependencies", "Business", "Execution"]:
        assert get("/flow/" + mode + "/" + quote(start, safe=""), repo, depth=4)[
            "roads"
        ]
    for q in [
        "Explain the complete customer-transaction workflow",
        "Which modules are affected if post_transaction changes?",
        "How does data flow from API to database?",
    ]:
        a = post("/ai/ask", repo, question=q, selection=core)
        assert a["grounding"] == "grounded" and a["evidence_node_ids"]
    card = keys["app"]
    evidence = post("/ai/ask", card, question="What are the dependencies of COACTUPC?")
    assert "CVCRD01Y" in evidence["answer_md"]
    book = next(
        i
        for i, n in load(card).nodes.items()
        if n.kind == "copybook" and n.name == "CVCRD01Y"
    )
    assert post("/impact", card, ids=[book])["affected"]
    assert get("/contracts/copybook/" + quote(book, safe=""), card)["json_schema"][
        "properties"
    ]
    domain = load(card).nodes[book].domain_id
    assert post("/modernize/plan", card, domain=domain)["domain"] == domain
    assert get("/lenses/complexity", repo)
    timeline = get("/git/snapshots", keys["tutorial"])
    assert 0 < len(timeline) <= 30
    assert get("/git/snapshot/" + timeline[-1]["sha"], keys["tutorial"])["files"]
    for scores in get("/eval/trust", repo).values():
        assert scores["precision"] >= 0.95 and scores["recall"] >= 0.85
    assert get("/tours", repo)
    for fmt in ["svg", "html", "json", "mermaid", "md"]:
        res = client.post("/export", json={"repo": repo, "level": 3, "format": fmt})
        assert res.status_code == 200 and len(res.content) > 60
    return repo, start, end, core


if __name__ == "__main__":
    for i in range(3):
        repo, start, end, core = demo()
        print(f"API demo pass {i + 1}/3")
    for url, kwargs in [
        ("/nodes/" + quote(core, safe="") + "/neighbors", {}),
        ("/flow/cfg/" + quote(core, safe=""), {}),
        ("/paths", {"from": start, "to": end}),
    ]:
        timings = []
        for _ in range(30):
            t = perf_counter()
            get(url, repo, **kwargs)
            timings.append((perf_counter() - t) * 1000)
        print(url.split("/")[1], "p95", round(quantiles(timings, n=20)[18], 2), "ms")
