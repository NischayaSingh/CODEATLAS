"""What CodeAtlas answers about some small projects, as JSON. Runs inside a copy of it.

The routes are asked as the app asks them. The TypeScript is run by Node.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

HOME = Path(tempfile.mkdtemp())
os.environ.update(CODEATLAS_DATA=str(HOME / "data"), CODEATLAS_ENABLE_WORKSPACE="1")

from codeatlas.api import app  # noqa: E402
from codeatlas.indexing.engine import index  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FILES = {
    "shop": {
        "app.py": "from tax import rate\n\n\ndef total(x):\n    return x * rate(x)\n\n\n"
        "def total_of_all(xs):\n    return sum(total(x) for x in xs)\n\n\n"
        "def one_line(x): return x\n",
        "tax.py": "def rate(x):\n    if x > 9:\n        return rate(x - 1)\n"
        "    return 2\n\n\ndef even(n):\n    return not n or odd(n - 1)\n\n\n"
        "def odd(n):\n    return n and even(n - 1)\n",
        "tests/test_app.py": "from app import total\n\n\ndef test_tot():\n"
        "    assert total(1) == 2\n",
    },
    "nothing but a text": {"README.md": "Only words.\n"},
    "one file without a link": {"alone.py": "X = 1\n"},
    **{
        f"5 Python files and {n} in Ruby": {
            **{f"m{i}.py": f"def f{i}():\n    return {i}\n" for i in range(5)},
            **{f"r{i}.rb": "puts 1\n" for i in range(n)},
        }
        for n in (0, 1, 2)
    },
}
client = TestClient(app, raise_server_exceptions=False)


def asked(address, **query):
    r = client.get(address, params=query)
    if r.status_code != 200:
        return f"{r.status_code}: {r.text[:120]}"
    said = r.json()
    if isinstance(said, dict):
        # What differs from run to run.
        said.pop("timings", None)
    return said


def named(nodes):
    return nodes if isinstance(nodes, str) else [n["name"] for n in nodes]


found = {
    name: {}
    for name in (
        "GET /search",
        "GET /locate",
        "GET /repos/{repo}/dependency-cycles",
        "GET /repos/{repo}/stats",
        "GET /nodes/{key:path}/neighbors",
    )
}
for name, files in FILES.items():
    root = HOME / name.replace(" ", "-")
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    g = index(root)
    stats = asked(f"/repos/{g.id}/stats")
    if isinstance(stats, dict):
        stats = {k: stats[k] for k in ("files", "nodes", "unresolved_ratio", "gap")}
    found["GET /repos/{repo}/stats"][name] = json.dumps(stats)
    if name != "shop":
        continue
    for q in ("tot", "total", "rate", "app", "test", "zzz", ""):
        found["GET /search"][f"q={q!r}"] = json.dumps(
            named(asked("/search", repo=g.id, q=q))
        )
    for path in ("app.py", "tax.py"):
        for line in range(1, len(files[path].splitlines()) + 2):
            said = asked("/locate", repo=g.id, path=path, line=line)
            found["GET /locate"][f"{path} line {line}"] = json.dumps(
                said and f"{said['kind']} {said['name']}"
            )
    found["GET /repos/{repo}/dependency-cycles"][name] = json.dumps(
        [
            [i.rpartition(".")[2] for i in ring]
            for ring in asked(f"/repos/{g.id}/dependency-cycles")
        ]
    )
    for n in sorted(g.nodes.values(), key=lambda n: n.id):
        if n.kind != "function":
            continue
        for way in ("both", "up", "down"):
            for depth in (1, 2, 3):
                place = f"/nodes/{quote(n.id, safe='')}/neighbors"
                r = asked(place, repo=g.id, dir=way, depth=depth)
                found["GET /nodes/{key:path}/neighbors"][f"{n.name} {way} {depth}"] = (
                    json.dumps(
                        [sorted(named(r["nodes"])), sorted(e["id"] for e in r["edges"])]
                    )
                )
script = Path(__file__).with_name("observe_codeatlas.mjs")
done = subprocess.run(
    [os.environ["NODE"], str(script), "frontend/src", os.environ["TYPESCRIPT"]],
    capture_output=True,
    text=True,
    check=True,
)
print(json.dumps({**found, **json.loads(done.stdout)}))
