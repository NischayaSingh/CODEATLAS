import argparse
import json
from pathlib import Path

from .indexing.engine import index


def evaluate(root):
    expected = json.loads((root / "expected_edges.json").read_text())
    gold = {tuple(row) for row in expected["edges"]}
    g = index(root, persist=False)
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
        "labelled": len(gold),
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
    import sys

    if sys.argv[1:2] == ["trace"]:
        from .live.traffic import trace

        return trace(sys.argv[2:])
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["eval", "index", "diff", "baseline"])
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("--base", default="HEAD~1")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument(
        "--approve", action="store_true", help="write the structure down as agreed"
    )
    args = parser.parse_args()
    if args.command == "baseline":
        from .analysis.drift import NAME, approve, drift, told

        if args.approve:
            target, many = approve(args.path)
            print(f"Wrote {many} entries to {target}. Commit it to agree on them.")
            return
        result = drift(args.path)
        if result is None:
            parser.error(f"There is no {NAME} yet. Run it once with --approve.")
        print(told(result))
        # New links alone are news. A broken rule or a new circle stops a build.
        raise SystemExit(int(any(f.kind != "link" for f in result.new)))
    if args.command == "diff":
        from .analysis.guardian import markdown, review

        report = review(args.path, args.base, args.head)
        print(markdown(report) if args.markdown else json.dumps(report, indent=2))
        return
    if args.command == "eval":
        result = evaluate(Path(args.path))
        print(json.dumps(result, indent=2))
        raise SystemExit(
            int(
                result["precision"] < 0.95
                or result["recall"] < 0.85
                or bool(result["missing_unresolved"])
            )
        )
    if args.path.startswith("https://"):
        from time import sleep

        from .indexing.ingest import Request, jobs, submit
        from .indexing.store import load

        job = submit(Request(url=args.path))
        while jobs[job.id].state not in {"done", "failed"}:
            sleep(0.1)
        if jobs[job.id].state == "failed":
            parser.error(jobs[job.id].message)
        g = load(jobs[job.id].repo)
    else:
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
