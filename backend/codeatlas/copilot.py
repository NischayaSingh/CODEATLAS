import hashlib
import json
import os
import re

from pydantic import BaseModel, Field

from .engine import db
from .flow import explore
from .intel import directions, impact


class Question(BaseModel):
    repo: str
    question: str = Field(min_length=1, max_length=4000)
    selection: str = ""


class Answer(BaseModel):
    answer_md: str
    evidence_node_ids: list[str]
    evidence_edge_ids: list[str]
    highlighted_path: list[str] = Field(default_factory=list)
    grounding: str
    tool_trace: list[str]
    cached: bool = False
    mode: str = "offline"


def validate(g, text, allowed):
    cited = []
    rejected = []

    def replace(m):
        key = m[1]
        if key in g.nodes and key in allowed:
            cited.append(key)
            return m[0]
        rejected.append(key)
        return "[unverified reference]"

    safe = re.sub(r"\[\[node:(.*?)\]\]", replace, text)
    return (
        safe,
        list(dict.fromkeys(cited)),
        ("partial" if rejected else "grounded") if cited else "ungrounded",
    )


def ask(g, q):
    cache_key = hashlib.sha256(
        (
            g.model_dump_json()
            + q.model_dump_json()
            + os.getenv("CODEATLAS_MODEL", "offline")
        ).encode()
    ).hexdigest()
    with db() as conn:
        conn.execute(
            "create table if not exists ai_cache(key text primary key,answer text)"
        )
        row = conn.execute(
            "select answer from ai_cache where key=?", (cache_key,)
        ).fetchone()
        if row:
            return Answer.model_validate_json(row[0]).model_copy(
                update={"cached": True}
            )
    words = q.question.lower()
    candidates = sorted(
        (
            n
            for n in g.nodes.values()
            if len(n.name) > 2
            and n.name.lower() in words
            and n.kind not in {"file", "domain", "package", "module", "external_api"}
        ),
        key=lambda n: (-len(n.name), n.id),
    )
    chosen = candidates[0] if candidates else g.nodes.get(q.selection)
    trace = ["search_symbols"]
    ids = []
    steps = []
    route = []

    def cite(i):
        ids.append(i)
        return f"[[node:{i}]]"

    entries = [n for n in g.nodes.values() if n.is_entry_point]

    def rank(n):
        return (
            sum(t in n.qualname.lower() for t in re.findall(r"[a-z]{3,}", words)),
            n.kind == "endpoint",
        )

    entry = max(entries, key=rank, default=None)
    if any(w in words for w in ["impact", "affected", "changes", "changing", "break"]):
        trace.append("impact")
        if chosen:
            r = impact(g, [chosen.id])
            steps = [
                f"Changing {cite(chosen.id)} reaches {len(r.affected)} upstream symbols. Risk score {r.risk}/100."
            ]
            steps += [
                f"{cite(a.id)} is {a.distance} hops upstream." for a in r.affected[:15]
            ]
    elif any(w in words for w in ["database", "reach", "directions", "data flow"]):
        trace.extend(["list_entry_points", "list_tables", "find_paths"])
        tables = sorted(
            (n for n in g.nodes.values() if n.kind == "table"), key=rank, reverse=True
        )
        endpoints = sorted(
            (n for n in entries if n.kind == "endpoint"), key=rank, reverse=True
        )
        for entry in endpoints:
            for table in tables:
                paths = directions(g, entry.id, table.id, 1)
                if paths and paths[0].directed:
                    route = paths[0].nodes
                    steps = [
                        f"{cite(e.src)} {e.kind.lower().replace('_', ' ')} {cite(e.dst)} (line {e.evidence[0].line})."
                        for e in paths[0].steps
                    ]
                    break
            if steps:
                break
    elif any(w in words for w in ["workflow", "execution", "transaction flow"]):
        trace.extend(["list_entry_points", "get_exec_path"])
        if entry:
            d = explore(g, entry.id, "Execution", 4)
            steps = [f"The workflow begins at {cite(entry.id)}."]
            steps += [
                f"{cite(e.src)} {e.label.lower().replace('_', ' ')} {cite(e.dst)}."
                for e in d.roads[:25]
            ]
    elif chosen:
        trace.extend(["get_node", "get_neighbors"])
        edges = [
            e for e in g.edges if e.kind != "CONTAINS" and chosen.id in {e.src, e.dst}
        ]
        if chosen.kind == "program":
            children = {n.id for n in g.nodes.values() if n.parent_id == chosen.id}
            edges.extend(
                e for e in g.edges if e.src in children and e.kind != "CONTAINS"
            )
        steps = [
            f"{cite(chosen.id)} is a {chosen.kind} at {chosen.path or 'an external boundary'}, line {chosen.start_line}."
        ]
        steps += [
            f"{cite(e.src)} {e.kind.lower().replace('_', ' ')} {cite(e.dst)} (line {e.evidence[0].line})."
            for e in edges[:25]
        ]
    text = (
        "\n".join(steps)
        or "The indexed graph has insufficient evidence for this question."
    )
    mode = "offline"
    if ids and os.getenv("CODEATLAS_MODEL"):
        try:
            from litellm import completion

            response = completion(
                model=os.environ["CODEATLAS_MODEL"],
                messages=[
                    {
                        "role": "system",
                        "content": "Answer using only the supplied verified facts. Cite every symbol as [[node:ID]]. Preserve edge directions and relationship types.",
                    },
                    {
                        "role": "user",
                        "content": json.dumps({"question": q.question, "facts": steps}),
                    },
                ],
                timeout=8,
                num_retries=0,
            )
            proposal = response.choices[0].message.content
            checked, refs, badge = validate(g, proposal, set(ids))
            if badge == "grounded" and refs:
                text = checked
                mode = "model"
        except Exception:  # noqa: BLE001 - provider failures use the local answer
            trace.append("provider_unavailable")
    text, refs, badge = validate(g, text, set(ids))
    refset = set(refs)
    answer = Answer(
        answer_md=text,
        evidence_node_ids=refs,
        evidence_edge_ids=[
            e.id
            for e in g.edges
            if e.kind != "CONTAINS" and e.src in refset and e.dst in refset
        ],
        highlighted_path=route,
        grounding=badge,
        tool_trace=trace,
        mode=mode,
    )
    with db() as conn:
        conn.execute(
            "insert or replace into ai_cache values(?,?)",
            (cache_key, answer.model_dump_json()),
        )
    return answer
