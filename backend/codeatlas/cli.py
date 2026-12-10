import argparse
import json
from pathlib import Path

from .engine import index


def evaluate(root):
    expected = json.loads((root / "expected_edges.json").read_text())
    gold = {tuple(row) for row in expected["edges"]}
    g = index(root)
    actual = {
        (g.nodes[e.src].qualname, e.kind, g.nodes[e.dst].qualname)
        for e in g.edges
        if e.kind != "CONTAINS" and e.resolution != "unresolved"
    }
    unresolved = {
        (g.nodes[e.src].qualname, g.nodes[e.dst].qualname)
        for e in g.edges
        if e.resolution == "unresolved"
    }

    def score(a, b):
        tp = len(a & b)
        p = tp / len(a) if a else float(not b)
        r = tp / len(b) if b else float(not a)
        return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0}

    return {
        **score(actual, gold),
        "per_kind": {
            k: score({e for e in actual if e[1] == k}, {e for e in gold if e[1] == k})
            for k in sorted({e[1] for e in actual | gold})
        },
        "missed": sorted(gold - actual),
        "extra": sorted(actual - gold),
        "missing_unresolved": sorted(
            set(map(tuple, expected["unresolved"])) - unresolved
        ),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["eval", "index"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "eval":
        result = evaluate(args.path)
        print(json.dumps(result, indent=2))
        raise SystemExit(
            int(
                result["precision"] < 0.95
                or result["recall"] < 0.85
                or bool(result["missing_unresolved"])
            )
        )
    g = index(args.path)
    print(
        json.dumps(
            {
                "id": g.id,
                "files": len(g.sources),
                "nodes": len(g.nodes),
                "edges": len(g.edges),
                "timings": g.timings,
                "errors": g.errors,
            }
        )
    )


if __name__ == "__main__":
    main()
