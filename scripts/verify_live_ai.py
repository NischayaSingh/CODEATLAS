"""Run a fresh model request using only the bundled transaction fixture."""

import os
from tempfile import TemporaryDirectory

from codeatlas.api import app
from codeatlas.indexing.engine import index
from fastapi.testclient import TestClient

if not os.getenv("CODEATLAS_MODEL"):
    raise SystemExit("Configure CODEATLAS_MODEL and its provider first.")
with TemporaryDirectory() as directory:
    os.environ["CODEATLAS_DATA"] = directory
    graph = index("demo/transactions")
    key = next(n.id for n in graph.nodes.values() if n.qualname.endswith(".validate"))
    with TestClient(app) as client:
        response = client.post(
            "/ai/ask",
            json={
                "repo": graph.id,
                "selection": key,
                "question": "Call get_node for the validate function using the ID from the first fact before answering. Then return only the first provided fact verbatim, preserving its full [[node:ID]] citation. /no_think",
            },
        )
        response.raise_for_status()
        answer = response.json()
        print(answer)
        if (
            answer["cached"]
            or answer["mode"] != "model"
            or answer["grounding"] != "grounded"
            or answer["tool_trace"].count("get_node") < 2
            or key not in answer["evidence_node_ids"]
        ):
            raise SystemExit("Live grounding check failed")
