import asyncio
import json
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from codeatlas.analysis.intel import impact
from codeatlas.api import app
from codeatlas.indexing.engine import index
from codeatlas.live.traffic import compare, trace


def test_presence():
    with (
        TestClient(app) as client,
        client.websocket_connect("/ws/room/test") as follower,
    ):
        with client.websocket_connect("/ws/room/test") as presenter:
            state = dict(
                x=0.2,
                y=0.4,
                panX=0.15,
                panY=-0.1,
                scale=2,
                level=3,
                selected="service",
                presenting=True,
            )
            presenter.send_json(state)
            message = follower.receive_json()
            assert message["state"] == state
            presenter.close()
            assert follower.receive_json() == {"user": message["user"], "state": None}


def test_trace(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "checkout.py"
    path.write_text(
        "def pay(): pass\ndef checkout():\n    for _ in range(3): pay()\ncheckout()\n"
    )
    trace(["--", "python", str(path)])
    result = compare(index(tmp_path))
    assert any(e.weight == 3 and e.kind == "RUNTIME_CALLS" for e in result.observed)
    path.write_text("pass\n")
    assert not compare(index(tmp_path)).observed


def test_recorded_calls_count_in_the_report(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.chdir(root)
    path = root / "app.py"
    path.write_text(
        "import functools\n"
        "def handler(x): return x\n"
        "def lookup(name): return globals()[name]\n"
        "def test_run():\n"
        "    call = functools.partial(sorted, key=lookup('handler'))\n"
        "    assert call([2, 1]) == [1, 2]\n"
        "test_run()\n"
    )
    g = index(root)
    key = next(n.id for n in g.nodes.values() if n.name == "handler")
    assert not impact(g, [key]).affected
    trace(["--", "python", str(path)])
    # `sorted` stands between the two, so only a run can tell.
    found = impact(index(root), [key])
    assert "test_run" in {g.nodes[a.id].name for a in found.affected}


def test_mcp(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    graph = index(Path(__file__).resolve().parents[2] / "demo/transactions")

    async def check():
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "codeatlas.mcp_server", graph.id],
            env={
                k: os.environ[k]
                for k in ("CODEATLAS_DATA", "PYTHONPATH")
                if k in os.environ
            },
        )
        async with stdio_client(server) as streams, ClientSession(*streams) as session:
            await session.initialize()
            assert len((await session.list_tools()).tools) == 11
            result = await session.call_tool("list_tables", {})
            assert not result.isError and json.loads(result.content[0].text)

    asyncio.run(check())


def test_spring_jpa(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    (tmp_path / "Ledger.java").write_text(
        'package data;\n@Entity\n@Table(name="payments")\npublic class Ledger {\n public static void save() {}\n}'
    )
    (tmp_path / "Api.java").write_text(
        'package web;\nimport data.Ledger;\n@RequestMapping("/api")\npublic class Api {\n @PostMapping("/post")\n public void post() { Ledger.save(); }\n}'
    )
    g = index(tmp_path)
    edges = {
        (g.nodes[e.src].qualname, e.kind, g.nodes[e.dst].qualname)
        for e in g.edges
        if e.resolution != "unresolved"
    }
    assert ("POST /api/post", "ROUTES_TO", "web.Api.post") in edges
    assert ("web.Api.post", "CALLS", "data.Ledger.save") in edges
    assert ("data.Ledger", "MAPS_TO", "payments") in edges
